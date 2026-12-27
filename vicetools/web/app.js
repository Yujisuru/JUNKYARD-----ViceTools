// ViceTools - GPL-3.0-or-later. The window: what to start from, the piece, and its details.
import {shape} from './shapes.js';
import {createStage} from './stage.js';
import {say, moment} from './done.js';
import {createLibrary} from './library.js';
import {together, people} from './names.js';

const $ = (s, r = document) => r.querySelector(s);
const esc = t => String(t ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const icon = (n, more = '') => `<svg class="i ${more}" aria-hidden="true"><use href="#${n}"/></svg>`;
const plural = (n, one, many = one + 's') => `${n.toLocaleString()} ${n === 1 ? one : many}`;
const Who = w => w === 'jason' ? 'Jason' : 'Lucia';
const WINDOW = Math.random().toString(36).slice(2, 12), PING = '/api/ping?page=' + WINDOW;
const DRAW = {top: 'tee', jacket: 'cardigan', dress: 'dress', trousers: 'trousers', leggings: 'leggings', skirt: 'skirt', bodysuit: 'swimsuit', briefs: 'briefs', bandeau: 'bra', socks: 'socks', gloves: 'gloves'};
const TOOLS = [['look', 'Look around (1)', 'mouse-pointer-click'], null, ['grab', 'Pull (2)', 'hand'], ['push', 'Push out, Shift: in (3)', 'maximize-2'], ['smooth', 'Smooth (4)', 'waves'], ['erase', 'Cut away (5)', 'eraser'], ['line', 'Straight cut (6)', 'slice'], null,
  ['paint', 'Paint (7)', 'brush'], ['stamp', 'Put a picture on it (8)', 'stamp'], ['fill', 'Fill the whole part (9)', 'paint-bucket'], ['pick', 'Pick a colour (0)', 'pipette']];

const S = {mode: 'library', st: null, W: null, p: null, part: null, ltab: 'make', rtab: 'model', who: 'lucia', tool: 'look', q: '', slot: '', gopen: null, files: null, fq: '', shown: 60, pose: '', bones: null, bone: '', choose: null, move: {}, cut: null, layer: '', found: '', to: null, checked: '', okd: new Set(), apart: false, stroking: false, asked: 0, blending: false, target: null,
  brush: {radius: 0.05, strength: 0.5, soft: 0.5, colour: '#fd5d62', mirror: true, turn: 0, stamp: null, stampUrl: ''}, loaded: new Map(), who3d: '', model: 'plain', person: null, cast: null};
let stage = null;

// ---- talking to the app
async function gone() {
  for (let i = 0; i < 3; i++) { try { await fetch('/api/ping'); return; } catch { await new Promise(r => setTimeout(r, 700)); } }
  if (!$('#gone').matches(':popover-open')) $('#gone').showPopover();
}
async function api(path, body, raw) {
  const o = body === undefined ? {} : {method: 'POST', headers: {'X-JUNKYARD': '1'}, body: raw ? body : JSON.stringify(body)};
  let r;
  try { r = await fetch(path, o); } catch { await gone(); throw new Error('ViceTools didn\'t answer. Try that again.'); }
  if (r.ok && /\.(bin|glb)\b/.test(path)) return r.arrayBuffer();
  const t = await r.text();
  let d = null;
  try { d = JSON.parse(t); } catch { /* a plain answer */ }
  if (!r.ok || d?.error) throw new Error(d?.error || t || `Error ${r.status}`);
  return d;
}
const toast = say;
const guard = f => async (...a) => { try { return await f(...a); } catch (e) { toast(e.message, 'bad'); busy(''); } };
let busyLate = 0;
function busy(t) { clearTimeout(busyLate); if (!t) { $('#busy').hidden = true; return; } busyLate = setTimeout(() => { $('#busy').hidden = false; $('#busy-x').textContent = t; }, 180); }

// one change after another: the answer to each is the whole project
let line = Promise.resolve();
function act(path, body, {say = 'Working', quiet = false, raw = false} = {}) {
  const of = S.p?.id;                                                          // it belongs to the project that is open now, also when another one is open by the time it is sent
  const run = async () => {
    const x = !raw && body.part && S.p?.id === of ? partOf(body.part) : null;
    if (x === undefined || x && (path === '/api/pattern' && !x.pattern || body.do === 'set' && body.layer && !x.layers?.some(y => y.id === body.layer))) return {};   // the part or the layer was deleted, or changed by hand, meanwhile
    if (!quiet) busy(say);
    try {
      const r = await api(path, raw ? body : {id: of, ...body}, raw);
      if (r.project && (r.project.id !== of || S.p?.id === of)) await take(r.project);
      if (r.projects) { S.st.projects = r.projects; if (S.ltab === 'mine') drawLeft(); }
      if (r.said) toast(path === '/api/undo' ? `${body.forward ? 'Done again' : 'Undone'}: ${r.said}` : r.said);
      return r;
    } catch (e) {
      if (of && path !== '/api/new' && S.p?.id !== of) return {};                      // of a project that is closed: nothing to say about it here
      throw e;
    } finally { busy(''); }
  };
  const p = line.then(run, run);
  line = p.catch(() => {});
  return p;
}
const doing = guard(act);
async function shot(q, pic) {                                                   // a picture to look at: a data address, a file, or '' for none
  const blob = !pic ? new Blob([]) : typeof pic === 'string' ? await (await fetch(pic)).blob() : pic;
  await act('/api/shot?' + new URLSearchParams({id: S.p.id, ...q}), blob, {quiet: true, raw: true});
}

// ---- the project
const partOf = id => S.p?.parts.find(x => x.id === id);
const now = () => partOf(S.part) || S.p?.parts[0] || null;
const image = src => new Promise((ok, no) => { const i = new Image(); i.onload = () => ok(i); i.onerror = () => no(new Error('A picture couldn\'t be shown.')); i.src = src; });

const deleted = new Set();                                                      // projects that were deleted: an answer that was still on its way doesn't bring them back
async function take(p, fresh = false) {
  if (deleted.has(p.id)) return;
  const other = !S.p || S.p.id !== p.id;
  if (other && !p.same_body) toast(`This piece was made on ${Who(p.who)}'s body from your game, which can't be read now. Connect the game in JUNKYARD's Setup before you go on with it.`, 'bad');
  S.p = p;
  S.found = '';
  if (other || fresh) { S.loaded.clear(); for (const id of stage?.ids() || []) stage.remove(id); S.bones = null; S.bone = ''; S.choose = null; S.cut = null; S.move = {}; S.layer = ''; S.to = null; S.who = p.who; if (S.pose) { S.pose = ''; $('#v-pose').value = ''; } setTool('look'); }
  if (!partOf(S.part)) S.part = p.parts[0]?.id || null;
  const r = S.st.projects.find(x => x.id === p.id);
  if (r) { Object.assign(r, {name: p.name, who: p.who, parts: p.parts.length}); S.st.projects = [r, ...S.st.projects.filter(x => x !== r)]; }
  drawBar();
  drawRight();
  drawLeft();
  await sync(other || fresh);
  if (other) try { localStorage.setItem('vt-project', p.id); } catch { /* not kept */ }
  thumbSoon();
}
async function lead() {
  const who = S.p?.who || S.who, key = who + '|' + S.pose;
  if (S.who3d === key || !stage) return;
  const buf = await api('/api/body.bin?' + new URLSearchParams({who, pose: S.pose}));
  const had = S.who3d.split('|')[0];
  S.who3d = key;
  S.body = stage.setBody(buf);
  stage.posed(!!S.pose);
  if (had !== who) { stage.goTo(false, null, !had); if (S.model !== 'plain') wear(S.model, false); else drawModel(); }
}
async function sync(all = false) {                                             // bring the stage to what the project says
  if (!stage) return;
  await lead();
  const p = S.p;
  if (!p) return;
  for (const id of stage.ids()) if (!partOf(id)) { stage.remove(id); S.loaded.delete(id); }
  for (const x of p.parts) {
    const had = S.loaded.get(x.id) || {}, shape_ = x.mesh + '|' + S.pose;
    if (had.shape !== shape_) {
      const buf = await api('/api/part.bin?' + new URLSearchParams({id: p.id, part: x.id, pose: S.pose}));
      if (S.p !== p && S.p?.id !== p.id) return;
      stage.setPart(x.id, buf);
      had.shape = shape_;
    }
    if (had.picture !== x.picture) { stage.picture(x.id, await image('/api/picture.png?' + new URLSearchParams({id: p.id, name: x.picture}))); had.picture = x.picture; }
    if (had.bump !== x.bump_map) { stage.relief(x.id, x.bump_map ? await image('/api/picture.png?' + new URLSearchParams({id: p.id, name: x.bump_map})) : null, x.look.bump); had.bump = x.bump_map; }
    S.loaded.set(x.id, had);
    stage.look(x.id, x.look);
    stage.show(x.id, x.on);
  }
  dressPerson();
  if (S.choose) stage.regions(S.choose);
  if (S.bone) showBone(S.bone);
  drawSheet();
  if (all && p.parts.length) stage.focus(false);
}
const openProject = guard(async id => { busy('Opening'); try { await take(await api('/api/project?id=' + id), true); } finally { busy(''); } });
let thumbLate = 0, lastThumb = '';
function thumbSoon() {
  clearTimeout(thumbLate);
  thumbLate = setTimeout(async () => {
    const p = S.p, key = p && p.id + JSON.stringify(p.parts.map(x => [x.mesh, x.picture, x.look, x.on]));
    if (!p?.parts.length || key === lastThumb || S.pose || S.tool !== 'look' && !document.hidden && Date.now() - lastTouch < 4000) return;
    const url = stage?.still(384);
    if (!url) return;
    lastThumb = key;
    const blob = await (await fetch(url)).blob();
    await fetch('/api/thumb?id=' + p.id, {method: 'POST', headers: {'X-JUNKYARD': '1'}, body: blob}).catch(() => {});
    const r = S.st.projects.find(x => x.id === p.id);
    if (r) { r.picture = true; r.at = Date.now(); }
    if (S.ltab === 'mine') drawLeft();
  }, 2500);
}
let lastTouch = 0;

// ---- who wears it: the plain body, or someone from the player's own game
const HALVES = {'Full body': 'TB', Swimsuit: 'TB', 'Trousers, shorts or skirt': 'B', Leggings: 'B', Underwear: 'B', Top: 'T', Shirt: 'T', Jacket: 'T', 'Sweater or hoodie': 'T', Gilet: 'T', 'Bra or bikini top': 'T'};
const whose = () => S.p?.who || S.who;
async function everyone(again) {                                              // the app's list, and everyone else that the batch made: most of those are only a number in the game
  if (S.cast && !again) return S.cast;
  const [c, {people: more}] = await Promise.all([fetch('characters.json').then(r => r.json()), api('/api/lib/more').catch(() => ({people: []}))]);
  const names = new Map(S.W.garments.flatMap(g => g.c.map(x => [x[0], g.n])));
  return S.cast = [...together(c.people, more, x => names.get(x)), ...c.looks].map(p => ({...p, t: ` ${p.n} ${p.m || ''} ${p.g || ''} `.toLowerCase()}));
}
function drawModel() {
  const el = $('#v-model'), ready = S.st?.game.ready, w = Who(whose()), v = S.model, p = v.includes('/') && S.cast?.find(x => x.i === v);
  el.innerHTML = `<option value="plain">Plain body</option>${ready ? `<option value="lead">${S.st.game.six ? `Real ${w}` : `${w} from your game`}</option>` : ''}${p ? `<option value="${esc(v)}">${esc(p.n)}</option>` : ''}${ready ? '<option value="else">Someone else...</option>' : ''}<option value="none">Nobody</option>`;
  el.value = v;
  if (el.selectedIndex < 0) el.value = 'plain';
}
let asking = 0;
const wear = guard(async (v, keep = true) => {                                  // put somebody on the stage
  if (!stage) return;
  if (v === 'else') { v = await choosePerson(); if (!v) { drawModel(); return; } }
  S.model = v;
  if (keep) api('/api/keep', {model: v}).catch(() => {});
  drawModel();
  stage.lead(v !== 'none');
  if (v === 'plain' || v === 'none' || !S.st.game.ready) { asking++; S.person = null; stage.personGone(); return; }
  const w = whose() === 'jason' ? 'J' : 'L', list = await everyone(), p = v === 'lead' ? list.find(x => x.w === w && x.i.startsWith('look/')) : list.find(x => x.i === v);
  if (!p || p.w !== w) { if (v !== 'lead') wear('lead'); return; }
  if (S.person?.id === p.i) return;
  const my = ++asking, name = v === 'lead' ? Who(whose()) : p.n;
  try {
    busy(`Taking ${name} from your game`);
    const r = await api('/api/person', {id: p.i, outfit: 0});
    if (my !== asking) return;
    if (r.busy) { S.model = 'plain'; drawModel(); return; }
    stage.personGone();
    S.person = {id: p.i, r, real: null};
    for (const x of [...r.parts].sort((a, b) => b.skin - a.skin)) {
      const data = await api('/api/garment.glb?' + new URLSearchParams({key: x.key, c: x.tone || !x.skin && colourOf(x.c) || ''}));
      if (my !== asking) return;
      await stage.person('npc|' + x.c, data, () => x.skin);
      dressPerson();
    }
    if (!S.st.game.six) return;
    busy(`Adding ${name}'s real face, skin and hair (the first time takes longer)`);
    const x = await api('/api/person/real', {id: p.i, codes: r.outfits[r.outfit], files: r.files});
    if (x.none || x.busy || my !== asking) return;
    const [one, hair] = await Promise.all([api('/api/person.glb?key=' + x.key), x.hair ? api('/api/person.glb?hair=1&key=' + x.key) : null]);
    if (my !== asking) return;
    await stage.person('real', one, n => !!x.parts[n]?.skin);
    if (hair) await stage.person('hair', hair, () => false);
    if (x.tone) for (const y of r.parts) if (y.skin && /(^|_)(hand|feet)_/.test(y.m)) await stage.person('npc|' + y.c, await api('/api/garment.glb?' + new URLSearchParams({key: y.key, c: x.tone})), () => true);
    S.person.real = x;
    dressPerson();
  } finally { if (my === asking) busy(''); }
});
const colourOf = c => { for (const g of S.W.garments) for (const x of g.c) if (x[0] === c) return x[2]; return ''; };
function slotOf(code) {                                                         // where a piece of theirs is worn
  const m = S.person.r.models[code] || '', t = m.split('_')[0], g = S.W.garments.find(x => x.c.some(c => c[0] === code)) || t && S.W.garments.find(x => (x.m || '').split('_')[0] === t);
  return g ? S.W.slots[g.s] : '';
}
function dressPerson() {                                                        // their own clothes, but for those the piece takes the place of
  if (!S.person || !stage) return;
  const {r, real} = S.person, mine = S.p?.parts.length ? S.p.slot : '', half = s => HALVES[s] || '', gone = c => { const s = slotOf(c); return !!mine && (s === mine || [...half(s)].some(h => half(mine).includes(h))); };
  const worn = r.outfits[r.outfit], off = new Set(worn.filter(gone)), parts = Object.values(real?.parts || {});
  const bare = h => !half(mine).includes(h) && !worn.some(c => !off.has(c) && half(slotOf(c)).includes(h));
  stage.personShows((key, part) => {
    if (key === 'real' || key === 'hair') { const q = real?.parts[part]; return !q || q.skin || (q.c ? worn.includes(q.c) && !off.has(q.c) : real.same); }
    const c = key.slice(4), y = r.parts.find(x => x.c === c);
    if (!y?.skin) return !off.has(c) && !parts.some(q => q.c === c);
    const h = /(^|_)(hand|feet)_/.exec(y.m);
    if (real && !(h && worn.some(x => off.has(x) || !parts.some(q => q.c === x)))) return false;   // the real skin is there; it is cut away under their own clothes
    return h && bare(h[2] === 'hand' ? 'T' : 'B') ? 'grey' : true;
  });
}
async function choosePerson() {
  const w = whose() === 'jason' ? 'J' : 'L', all = (await everyone()).filter(p => p.w === w), d = $('#dlg');
  const rows = q => people(all, q).slice(0, 60).map(p => `<button type="button" class="rowb plainrow" data-answer="${esc(p.i)}"><span><b>${esc(p.n)}</b><span class="sub">${p.i.startsWith('look/') ? `${Who(whose())}, ${esc(p.g)}` : p.k === 'cast' ? 'Story' : 'NPC'}</span></span></button>`).join('') || '<p class="none">Nobody found.</p>';
  d.innerHTML = `<div class="dlg"><header><h2 id="dlg-t">Who wears it?</h2><button type="button" class="round" data-close aria-label="Close">${icon('x')}</button></header><p>People from your own game with ${Who(whose())}'s body.</p><label class="search">${icon('search')}<input id="pq" type="search" placeholder="Name" autocomplete="off" spellcheck="false"></label><div class="pickmesh" id="prows">${rows('')}</div></div>`;
  $('#pq').addEventListener('input', e => { $('#prows').innerHTML = rows(e.target.value); });
  d.returnValue = '';
  d.showModal();
  return new Promise(ok => d.addEventListener('close', () => ok(d.returnValue), {once: true}));
}

// ---- the bar
function drawBar() {
  const p = S.p;
  $('#proj').innerHTML = p ? `<button type="button" class="name" id="proj-menu" title="${esc(p.name)}"><span>${esc(p.name)}</span>${icon('chevron-down', 's')}</button><small>${Who(p.who)}</small>` : '<small>No project open</small>';
  $('#undo').disabled = !p?.undo;
  $('#redo').disabled = !p?.redo;
  $('#send-btn').disabled = $('#check-btn').disabled = $('#blender').disabled = !p?.parts.some(x => x.on);
  $('#hello').hidden = !!p?.parts.length;
  const v = S.st?.junkyard;
  $('#link-pill .dot').className = 'dot ' + (v ? 'ok' : '');
  $('#link-pill span').textContent = v ? 'JUNKYARD is open' : 'JUNKYARD is closed';
  $('#link-pill').title = v ? 'What you send shows up there at once' : 'Open JUNKYARD';
}

// ---- left: what to start from
const garments = () => { const q = S.q.toLowerCase().split(/\s+/).filter(Boolean), w = S.who === 'jason' ? 'J' : 'L', s = S.slot === '' ? -1 : +S.slot; return S.W.garments.filter(g => g.w === w && (s < 0 || g.s === s) && q.every(x => g.t.includes(x))); };
const whoPick = () => `<div class="who2"><div class="who" role="group" aria-label="Who it is for">${['lucia', 'jason'].map(w => `<button type="button" data-who="${w}" aria-pressed="${S.who === w}"><i class="tube"></i>${Who(w)}</button>`).join('')}</div></div>`;
function drawLeft() {
  for (const b of document.querySelectorAll('[data-ltab]')) b.setAttribute('aria-selected', b.dataset.ltab === S.ltab);
  const el = $('#left'), keep = el.dataset.tab === S.ltab ? el.scrollTop : 0, focus = document.activeElement?.id, caret = document.activeElement?.selectionStart;
  el.dataset.tab = S.ltab;
  if (S.ltab === 'make') {
    el.innerHTML = `${whoPick()}<div class="kinds">${Object.entries(S.st.kinds).map(([k, x]) => `<button type="button" class="kind" data-kind="${k}">${shape(DRAW[k])}<span>${esc(x.n)}</span></button>`).join('')}
      <button type="button" class="kind wide" data-do="bring">${icon('file-up')}<span>Bring in a model<small>.glb, .fbx, .obj, VRChat, Sims 4 or Cyberpunk 2077 files. Clothes for another body are fitted to ${Who(S.who)}.</small></span></button></div>
      <p class="hint" style="margin-block-start:.875rem">Each piece is cut to ${Who(S.who)}'s body with sliders for its length, neckline, sleeves and fit. ${S.st.game.ready ? '' : 'Your game isn\'t connected, so the body is a stand-in. Connect it in JUNKYARD\'s Setup first for the best fit.'}</p>`;
  } else if (S.ltab === 'game') {
    const ready = S.st.game.ready;
    if (S.files !== null) {
      el.innerHTML = `<div class="finder"><button type="button" class="soft" data-do="files-off">${icon('shirt')}Back to the wardrobe</button><label class="search">${icon('search')}<input id="fq" type="search" placeholder="Part of a file's name" value="${esc(S.fq)}" autocomplete="off" spellcheck="false"></label></div>`
        + (S.files.rows ? `<p class="hint">${S.files.all > S.files.rows.length ? `The first ${S.files.rows.length} of ${plural(S.files.all, 'model')}` : plural(S.files.all, 'model')} of people's clothes and parts in your game.</p>${S.files.rows.map(n => `<div class="filerow"><span class="filename">${esc(n)}</span><button type="button" class="round small" data-file="${esc(n)}" title="Open it here" aria-label="Open ${esc(n)}">${icon('box')}</button><a class="round small" download href="/api/raw?name=${encodeURIComponent(n)}" title="Save the game's own file" aria-label="Save ${esc(n)}">${icon('file-down')}</a></div>`).join('')}` : '<p class="none"><span class="spin"></span></p>');
    } else {
      const rows = garments();
      el.innerHTML = `${whoPick()}<div class="finder" style="margin-block-start:.75rem"><label class="search">${icon('search')}<input id="q" type="search" placeholder="Name, colour or item code" value="${esc(S.q)}" autocomplete="off" spellcheck="false"></label>
        <select id="slot" aria-label="Kind"><option value="">All kinds</option>${S.W.slots.map((n, i) => `<option value="${i}" ${String(i) === S.slot ? 'selected' : ''}>${esc(n)}</option>`).join('')}</select></div>
        ${ready ? '' : `<div class="note">${icon('info')}<p>To open the game's clothes, connect your game in JUNKYARD's Setup.</p></div><div class="btns"><button type="button" class="soft" data-do="vrc">${icon('external-link')}Open JUNKYARD</button><button type="button" class="soft" data-do="again">${icon('refresh-cw')}Check again</button></div>`}
        <div class="rows">${rows.slice(0, S.shown).map(g => `<button type="button" class="rowb" data-g="${esc(g.k)}" aria-expanded="${S.gopen === g.k}"><span class="pic" style="--c:${g.c[0]?.[2] || '#8c899c'}">${shape(g.d)}</span><span><b>${esc(g.n)}</b><span class="sub">${plural(g.c.length, 'colour')}</span></span></button>${S.gopen === g.k ? `<div class="tint-list">${g.c.map(c => `<button type="button" data-open="${c[0]}" ${ready ? '' : 'disabled'} title="Open it as a project"><i style="--c:${c[2] || '#6b687b'}"></i>${esc(c[1] || 'Open')}</button>`).join('')}</div>` : ''}`).join('')}</div>
        ${rows.length > S.shown ? `<button type="button" class="soft more" data-do="more">Show more</button>` : rows.length ? '' : '<p class="none">No garment matches.</p>'}
        ${ready ? `<h4>Every model</h4><p class="hint">Look up a model by its file name, or save the game's own file.</p><button type="button" class="soft" data-do="files">${icon('search')}Search the files</button>` : ''}`;
    }
  } else {
    el.innerHTML = `<div class="btns" style="margin-block:0 .75rem"><button type="button" class="soft" data-do="new">${icon('plus')}Empty project</button></div>` + (S.st.projects.map(r => `<button type="button" class="card ${r.id === S.p?.id ? 'on' : ''}" data-project="${r.id}">${r.picture ? `<img alt="" src="/api/thumb.webp?id=${r.id}&v=${r.at || r.changed}">` : `<span class="blank">${icon('shirt')}</span>`}<span><b>${esc(r.name)}</b><small>${Who(r.who)}, ${plural(r.parts, 'part')}</small></span></button>`).join('') || '<p class="none">What you make is kept here.</p>');
  }
  el.scrollTop = keep;
  if (focus && $('#' + CSS.escape(focus), el)) { const f = $('#' + CSS.escape(focus), el); f.focus(); try { f.setSelectionRange(caret, caret); } catch { /* not a text field */ } }
}
async function where(what) {                                                   // into the open project, or a new one?
  if (!S.p?.parts.length || S.p.who !== S.who) return 'new';
  return ask({title: what, text: `"${S.p.name}" is open.`, buttons: [['here', `Add it to ${S.p.name}`, 'main'], ['new', 'Start a new project', 'soft']]});
}
const create = guard(async kind => {
  const n = S.st.kinds[kind].n, to = S.p && !S.p.parts.length && S.p.who === S.who ? 'here' : await where(`Make: ${n}`);
  if (!to) return;
  if (to === 'here') { const r = await act('/api/pattern', {kind}, {say: 'Cutting the cloth'}); S.part = r.part; } else await act('/api/new', {what: 'pattern', kind, who: S.who}, {say: 'Cutting the cloth'});
  setR('model');
  drawRight();
});
const openGarment = guard(async code => {
  const g = S.W.garments.find(x => x.k === S.gopen), c = g.c.find(x => x[0] === code);
  const r = await act('/api/new', {what: 'item', g: g.k, code, items: g.c.map(x => x[0]), m: g.m || '', who: g.w === 'J' ? 'jason' : 'lucia', colour: c[2] || null, name: g.n + (c[1] ? `, ${c[1]}` : ''), slot: S.W.slots[g.s]}, {say: S.st.game.six ? 'Reading it from your game (with SixNG this can take a minute)' : 'Reading it from your game'});
  if (r && !r.project.seen) toast(S.st.game.six ? 'SixNG has no picture of this one, so its colours are close, not exact.' : 'Its colours are close, not exact. With SixNG (JUNKYARD\'s Setup) you get the real ones, with prints.');
});

// ---- right: the piece
const words = (v, u) => u === '%' ? Math.round(v * 100) + '%' : u === 'mm' ? (v * 1000).toFixed(1) + ' mm' : u === 'cm' ? (v * 100).toFixed(1) + ' cm' : u === '°' ? v + '°' : String(+(+v).toFixed(2));
const slider = (attr, k, n, lo, hi, st, v, u) => `<label class="row"><span>${n}</span><output>${words(v, u)}</output><input type="range" data-${attr}="${k}" data-u="${u}" min="${lo}" max="${hi}" step="${st}" value="${v}"></label>`;
function setR(t) { S.rtab = t; drawRight(); }
function drawRight() {
  drawRail();
  for (const b of document.querySelectorAll('[data-rtab]')) b.setAttribute('aria-selected', b.dataset.rtab === S.rtab);
  if (S.rtab !== 'wear' && S.choose) endChoose();
  if (S.rtab !== 'model' && S.bone) { stage?.heat(now()?.id, null); S.bone = ''; }
  const el = $('#right'), keep = el.dataset.tab === S.rtab ? el.scrollTop : 0, p = S.p, x = now(), busyHere = document.activeElement?.closest?.('#right') && document.activeElement.matches('input[type=text], textarea, input[type=color]') ? document.activeElement : null;
  if (busyHere && el.dataset.tab === S.rtab && !busyHere.dataset.done) return;    // don't take a field away while it is typed in
  el.dataset.tab = S.rtab;
  if (!p) { el.innerHTML = '<p class="none">Start or open a project on the left.</p>'; return; }
  if (!x && S.rtab !== 'pack') { el.innerHTML = '<p class="none">This project is empty. Make a piece, or bring one in.</p>'; return; }
  el.innerHTML = {model: paneModel, picture: panePicture, wear: paneWear, options: paneOptions, pack: panePack}[S.rtab](p, x);
  el.scrollTop = keep;
  if (S.rtab === 'picture') { drawSheet(); swatches(); }
}
const partList = (p, x) => `<h3>Parts</h3>${p.parts.map(y => `<div class="part ${y === x ? 'on' : ''} ${y.on ? '' : 'offed'}"><button type="button" data-part="${y.id}" aria-pressed="${y === x}"><b>${esc(y.name)}</b><small>${plural(y.triangles, 'triangle')}</small></button><button type="button" class="round small" data-eye="${y.id}" aria-label="${y.on ? 'Leave out' : 'Show'} ${esc(y.name)}" title="${y.on ? 'Leave it out' : 'Show it'}">${icon(y.on ? 'eye' : 'eye-off')}</button></div>`).join('')}`;
function paneModel(p, x) {
  const k = x.pattern && S.st.kinds[x.pattern.kind], b = (d, n, i, t = '') => `<button type="button" class="soft" data-op="${d}" title="${esc(t)}">${icon(i)}${n}</button>`;
  const m = {sx: 1, sy: 1, sz: 1, x: 0, y: 0, z: 0, ry: 0, rx: 0, rz: 0, ...S.move}, total = p.parts.filter(y => y.on).reduce((a, y) => a + y.triangles, 0);
  return `${partList(p, x)}<p class="hint">${plural(x.points, 'point')}, ${plural(x.bones, 'bone')}.${total > 32000 ? ` The game's version is thinned to 32,000 triangles.` : ''}</p>
    ${k ? `<h3>${esc(k.n)}</h3>${k.p.map(s => s.of ? `<label class="row"><span>${esc(s.n)}</span></label><div class="choices">${s.of.map(([v, n]) => `<button type="button" class="chip" data-pat-set="${s.k}" data-v="${v}" aria-pressed="${x.pattern.sliders[s.k] === v}">${esc(n)}</button>`).join('')}</div>` : slider('pat', s.k, esc(s.n), s.lo, s.hi, s.u === '%' ? 0.01 : 1, x.pattern.sliders[s.k], s.u)).join('')}
      <p class="hint">The sliders cut the piece anew. Once you shape it with the tools, they go away.</p>` : ''}
    <h4>Shape</h4><div class="toolgrid">${b('smooth', 'Smooth it all', 'waves')}${b('out', 'Out of the skin', 'person-standing', 'Move what lies in the body out of it')}${b('inflate', 'Looser', 'expand', '3 mm outward')}${b('deflate', 'Tighter', 'minimize-2', '3 mm inward')}${b('finer', 'Finer mesh', 'grid-3x3', 'Each triangle in four')}${b('lighter', 'Lighter mesh', 'spline', 'Half the triangles')}
      ${b('mirror', 'Copy left to right', 'flip-horizontal-2', 'Both sides become alike')}${b('hem', 'Turn in the edges', 'unfold-vertical', 'Edges look as thick as cloth')}${b('thicken', 'Give it an inside', 'layers-2', '2 mm thick, closed along its edges')}${b('inside_out', 'Turn inside out', 'rotate-3d')}</div>
    <h4>Size and place</h4>${slider('mv', 'sx', 'Width', 0.6, 1.5, 0.01, m.sx, '%')}${slider('mv', 'sy', 'Height', 0.6, 1.5, 0.01, m.sy, '%')}${slider('mv', 'sz', 'Depth', 0.6, 1.5, 0.01, m.sz, '%')}${slider('mv', 'y', 'Up / down', -0.3, 0.3, 0.002, m.y, 'cm')}${slider('mv', 'z', 'Forward / back', -0.2, 0.2, 0.002, m.z, 'cm')}${slider('mv', 'x', 'Left / right', -0.2, 0.2, 0.002, m.x, 'cm')}${slider('mv', 'ry', 'Turn', -180, 180, 1, m.ry, '°')}${slider('mv', 'rx', 'Tilt', -90, 90, 1, m.rx, '°')}
      <div class="btns"><button type="button" class="soft" data-do="move" ${Object.keys(S.move).length ? '' : 'disabled'}>${icon('check')}Keep it there</button>${Object.keys(S.move).length ? `<button type="button" class="soft" data-do="move-off">${icon('rotate-ccw')}Put back</button>` : ''}</div>
    <h4>How it moves</h4><p class="hint">Each point follows some of the lead's bones. A new piece takes that from the skin under it.</p><div class="btns"><button type="button" class="soft" data-op="skin_weights">${icon('bone')}Take it from the skin</button><button type="button" class="soft" data-do="bones">${icon(S.bones ? 'eye-off' : 'eye')}${S.bones ? 'Hide the bones' : 'Show the bones'}</button></div>
      ${S.bones ? `<div class="bones" style="margin-block-start:.5rem">${S.bones.map(y => `<button type="button" data-bone="${esc(y.name)}" aria-pressed="${S.bone === y.name}"><span>${esc(y.name)}</span><span>${(y.share * 100).toFixed(1)}%</span></button>`).join('')}</div>` : ''}
    <h4>This part</h4><label class="field">Name<input type="text" data-name value="${esc(x.name)}" maxlength="60"></label><div class="btns"><button type="button" class="soft" data-op="copy">${icon('copy')}Copy</button><button type="button" class="soft" data-op="split">${icon('split')}Split loose parts</button><button type="button" class="soft danger" data-op="delete">${icon('trash-2')}Delete</button></div>`;
}
const chips = (p, x) => p.parts.length > 1 ? `<div class="choices">${p.parts.map(y => `<button type="button" class="chip" data-part="${y.id}" aria-pressed="${y === x}">${esc(y.name)}</button>`).join('')}</div>` : '';
function panePicture(p, x) {
  const f = x.fabric, l = x.look, two = f && S.st.fabrics.find(y => y[0] === f.kind)?.[4];
  return `${chips(p, x)}<div class="sheetpic" id="sheetpic"><canvas id="sheet"></canvas><canvas id="sheet-lines"></canvas></div>
    <div class="btns" style="margin-block:0 .25rem"><button type="button" class="soft" data-do="pic">${icon('image')}Replace</button><a class="soft" download href="/api/texture?id=${p.id}&part=${x.id}">${icon('file-down')}Save it</a><label class="check"><input type="checkbox" id="sheet-uv" ${S.noLines ? '' : 'checked'}><span>Mesh lines</span></label></div>
    <p class="hint">Paint on the piece with the brush, put a picture on it with the stamp, or save this, paint it in another program and bring it back with Replace.</p>
    ${paneLayers(p, x)}
    ${x.layers ? '' : `<h3>Fabric</h3>${x.painted && f ? '<p class="hint">Choosing a fabric replaces what you painted.</p>' : ''}<div class="fabrics">${S.st.fabrics.map(y => `<button type="button" data-fabric="${y[0]}" aria-pressed="${!x.painted && f?.kind === y[0]}"><i data-sw="${y[0]}"></i>${esc(y[1])}</button>`).join('')}</div>`}
    ${f && !x.painted && !x.layers ? `<div class="pair"><label>Colour <input type="color" data-fab="a" value="${f.a}"></label>${two ? `<label>Second <input type="color" data-fab="b" value="${f.b}"></label>` : ''}<label class="check"><input type="checkbox" data-fab="seams" ${f.seams ? 'checked' : ''}><span>Stitches</span></label></div>${slider('fab', 'scale', 'Pattern size', 0.3, 3, 0.05, f.scale, '%')}
      <label class="field">Picture size<select data-fab="side">${[512, 1024, 2048].map(n => `<option ${n === f.side ? 'selected' : ''}>${n}</option>`).join('')}</select></label>` : ''}
    <h3>Material</h3><div class="dye"><label class="check"><input type="checkbox" data-look="dyed" ${l.dye ? 'checked' : ''}><span>Dye</span></label><input type="color" data-look="dye" value="${l.dye || '#c2334d'}" ${l.dye ? '' : 'disabled'} aria-label="Dye colour"><input type="range" data-look="amount" min="0" max="1" step="0.05" value="${l.amount}" ${l.dye ? '' : 'disabled'} aria-label="Dye strength"></div>
    ${slider('look', 'light', 'Brightness', -1, 1, 0.05, l.light, '')}${slider('look', 'bump', 'Relief', 0, 3, 0.05, l.bump, '%')}
    <div class="btns"><button type="button" class="soft" data-do="relief">${icon('waves')}Relief from the picture</button><button type="button" class="soft" data-do="relief-file">${icon('image')}Relief from a file</button></div>
    <div class="stack"><label class="check"><input type="checkbox" data-look="inside" ${l.inside ? 'checked' : ''}><span>Show the inside too</span></label><label class="check"><input type="checkbox" data-look="holes" ${l.holes ? 'checked' : ''}><span>Cut out where the picture is clear</span></label></div>`;
}
// ---- layers: the picture as a stack, from the cloth up
const WHERES = [['all', 'Everywhere'], ['edge', 'Along the edges'], ['below', 'From below'], ['shape', 'Its own shape']];
const layerOf = (x, id) => x?.layers?.find(y => y.id === id);
const mark = y => { let h = 5381; for (const c of JSON.stringify({...y, name: 0, on: 0, opacity: 0})) h = h * 33 ^ c.charCodeAt(0); return (h >>> 0).toString(36); };
function paneLayers(p, x) {
  if (!x.layers) return `<h3>Layers</h3><p class="hint">Work in layers to put colours, fabrics, trims and pictures on top of each other, and change each one later. "Find its colours" takes this picture apart, so that you can change one colour of a print and leave the rest.</p>
    <div class="btns"><button type="button" class="soft" data-lay="begin">${icon('layers')}Work in layers</button><button type="button" class="soft" data-lay="colours">${icon('palette')}Find its colours</button></div>`;
  const rows = [...x.layers].reverse(), one = layerOf(x, S.layer);
  return `<h3>Layers</h3><p class="hint">The top one lies over the others. What you paint with the brush gets a layer of its own.</p>
    <div class="lays">${rows.map(y => `<div class="lay ${y === one ? 'on' : ''} ${y.on ? '' : 'offed'}"><div class="lay-row"><button type="button" class="round small" data-lay="eye" data-layer="${y.id}" title="${y.on ? 'Hide it' : 'Show it'}" aria-label="${y.on ? 'Hide' : 'Show'} ${esc(y.name)}">${icon(y.on ? 'eye' : 'eye-off')}</button>
      <button type="button" class="lay-name" data-lay="pick" data-layer="${y.id}" aria-expanded="${y === one}"><img alt="" loading="lazy" src="/api/layer.png?${new URLSearchParams({id: p.id, part: x.id, layer: y.id, v: mark(y) + x.mesh})}"><span><b>${esc(y.name)}</b><small>${LKIND[y.kind]}${y.where === 'edge' ? ', edges' : y.where === 'below' ? ', from below' : ''}${y.opacity < 1 ? `, ${Math.round(y.opacity * 100)}%` : ''}</small></span></button>
      ${y.kind === 'picture' ? '' : `<input type="color" data-lset="colour" data-layer="${y.id}" value="${y.colour}" aria-label="Colour of ${esc(y.name)}">`}</div>${y === one ? oneLayer(x, y) : ''}</div>`).join('')}</div>
    <div class="toolgrid" style="margin-block-start:.5rem"><button type="button" class="soft" data-ladd="colour">${icon('plus')}Colour</button><button type="button" class="soft" data-ladd="fabric">${icon('plus')}Fabric</button><button type="button" class="soft" data-ladd="trim">${icon('plus')}Trim on the edges</button><button type="button" class="soft" data-ladd="fade">${icon('plus')}Fade from below</button><button type="button" class="soft" data-ladd="picture">${icon('plus')}Picture</button><button type="button" class="soft" data-ladd="tint">${icon('plus')}Tint</button></div>
    <div class="btns"><button type="button" class="soft" data-lay="flat">${icon('image')}Make one picture of them</button></div>`;
}
const LKIND = {colour: 'Colour', fabric: 'Fabric', picture: 'Picture', tint: 'Tint'};
function oneLayer(x, y) {
  const at = x.layers.indexOf(y), b = (d, i, t, off = false) => `<button type="button" class="round small" data-lay="${d}" data-layer="${y.id}" title="${t}" aria-label="${t}" ${off ? 'disabled' : ''}>${icon(i)}</button>`, f = y.fabric, two = f && S.st.fabrics.find(z => z[0] === f.kind)?.[4];
  const same = y.paint ? x.layers.filter(z => z.paint === y.paint).length : 0, s = (k, n, lo, hi, st, u) => slider('lset', k, n, lo, hi, st, y[k], u);
  return `<div class="lay-more">
    ${y.kind === 'picture' ? '' : `<div class="choices">${['colour', 'fabric', 'tint'].map(k => `<button type="button" class="chip" data-lay="kind" data-layer="${y.id}" data-v="${k}" aria-pressed="${y.kind === k}" title="${{colour: 'One plain colour', fabric: 'Denim, leather, stripes and others, with their weave', tint: 'Colours what lies under it, its folds and print stay'}[k]}">${LKIND[k]}</button>`).join('')}</div>`}
    ${y.kind === 'fabric' ? `<label class="field">Fabric<select data-lfab="kind">${S.st.fabrics.map(z => `<option value="${z[0]}" ${z[0] === f.kind ? 'selected' : ''}>${esc(z[1])}</option>`).join('')}</select></label>${two ? `<div class="pair"><label>Second colour <input type="color" data-lfab="b" value="${f.b}"></label></div>` : ''}${slider('lfab', 'scale', 'Pattern size', 0.3, 3, 0.05, f.scale, '%')}` : ''}
    <label class="field">Where it shows<select data-lset="where">${WHERES.filter(([k]) => k !== 'shape' || y.mask).map(([k, n]) => `<option value="${k}" ${k === y.where ? 'selected' : ''}>${n}</option>`).join('')}</select></label>
    ${y.where === 'edge' ? s('width', 'Width', 0.002, 0.15, 0.001, 'cm') + s('soft', 'Softness', 0, 1, 0.05, '%') : y.where === 'below' ? s('up', 'Up to', 0, 1, 0.01, '%') + s('soft', 'Softness', 0, 1, 0.01, '%') : ''}
    ${s('opacity', 'Strength', 0, 1, 0.01, '%')}${s('light', 'Brightness', -1, 1, 0.05, '')}
    <div class="btns"><button type="button" class="soft" data-lay="found" data-layer="${y.id}" aria-pressed="${S.found === y.id}">${icon('scan-search')}${S.found === y.id ? 'Hide where it is' : 'Show where it is'}</button></div>
    <div class="btns"><button type="button" class="soft" data-lay="brush" data-layer="${y.id}" title="Paint on the piece where this layer should show">${icon('brush')}Brush on</button><button type="button" class="soft" data-lay="rub" data-layer="${y.id}" title="Paint on the piece where it should go away">${icon('eraser')}Rub away</button></div>
    <div class="btns"><button type="button" class="soft" data-lay="shape" data-layer="${y.id}" title="A black and white picture: it shows where the picture is white">${icon('image')}Shape from a picture</button>${y.kind === 'picture' ? `<button type="button" class="soft" data-lay="swap" data-layer="${y.id}">${icon('image')}Another picture</button>` : ''}${y.first && y.colour !== y.first ? `<button type="button" class="soft" data-lay="first" data-layer="${y.id}"><i class="dot-c" style="--c:${y.first}"></i>First colour</button>` : ''}</div>
    ${same > 1 ? `<label class="check"><input type="checkbox" id="lay-same" ${S.apart ? '' : 'checked'}><span>Same colour for all ${same} layers of this paint</span></label>` : ''}
    <div class="lay-tools">${b('up', 'arrow-up', 'Move it up', at === x.layers.length - 1)}${b('down', 'arrow-down', 'Move it down', !at)}${b('rename', 'pencil', 'Rename it')}${b('copy', 'copy', 'Copy it')}${b('remove', 'trash-2', 'Delete it', x.layers.length < 2)}</div></div>`;
}
const layers = (d, say = 'Painting') => doing('/api/layers', {part: now().id, ...d}, {say}).then(r => { if (r?.layer && d.do !== 'set') { S.layer = r.layer; drawRight(); } return r; });
const setLayer = (id, set, together = false) => layers({do: 'set', layer: id, set, together});
const LADD = {colour: {kind: 'colour'}, fabric: {kind: 'fabric', name: 'Denim', set: {fabric: {kind: 'denim', a: '#3b5a86', b: '#c9d6e6', seams: false}}}, trim: {kind: 'colour', name: 'Trim', set: {where: 'edge', width: 0.02, soft: 0}}, fade: {kind: 'colour', name: 'Fade', set: {where: 'below', up: 0.35, soft: 0.5}}, tint: {kind: 'tint'}};
const LAY = {
  begin: () => layers({do: 'begin'}), colours: () => layers({do: 'colours'}, 'Looking for its colours'),
  flat: guard(async () => { if (await ask({title: 'Make one picture of the layers?', text: 'It looks the same afterwards, but the layers can\'t be changed one by one any more. You can undo it.', buttons: [['ok', 'Make one picture', 'main'], ['', 'Keep the layers', 'soft']]})) await layers({do: 'flat'}); }),
  pick: id => { S.layer = S.layer === id ? '' : id; if (S.found) lookFor(''); stopBrush(); drawRight(); },
  eye: id => setLayer(id, {on: !layerOf(now(), id).on}),
  kind: (id, v) => setLayer(id, {kind: v}),
  found: id => lookFor(S.found === id ? '' : id),
  brush: id => brushOn(id, 'add'), rub: id => brushOn(id, 'take'),
  shape: id => { S.picFor = 'shape'; S.layer = id; $('#pic-file').click(); }, swap: id => { S.picFor = 'layer'; S.layer = id; $('#pic-file').click(); },
  first: id => layers({do: 'first', layer: id, together: !S.apart}),
  up: id => layers({do: 'move', layer: id, up: true}), down: id => layers({do: 'move', layer: id}), copy: id => layers({do: 'copy', layer: id}), remove: id => layers({do: 'remove', layer: id}),
  rename: guard(async id => { const n = await ask({title: 'Rename the layer', label: 'Name', value: layerOf(now(), id).name}); if (n) await setLayer(id, {name: n}); }),
};
const lookFor = guard(async id => {                                              // light one layer up on the piece
  const x = now(), had = S.loaded.get(x?.id);
  if (!had) return;
  S.found = id;
  had.picture = '';                                                             // the next look at the project puts the real one back
  if (id) { const img = await image('/api/found.png?' + new URLSearchParams({id: S.p.id, part: x.id, layer: id, v: x.picture})); if (S.found === id) stage.picture(x.id, img); } else await sync();
  drawRight();
  drawSheet();
});
function brushOn(id, way) {
  const go = () => { S.to = {part: now().id, layer: id, way}; setTool('paint'); };
  if (S.found) lookFor('').then(go); else go();
}
function stopBrush() { if (S.to) { S.to = null; stage?.set(S.brush); drawOpts(); } }
const MARKER = {add: '#ff2fb0', take: '#19e0d8'};

function paneWear(p) {
  const g = p.garment, by = S.choose || p.skin;
  return `<h3>Where it goes</h3><label class="field">Slot<select data-about="slot"><option value="">Choose a slot</option>${S.st.slots.map(n => `<option ${n === p.slot ? 'selected' : ''}>${esc(n)}</option>`).join('')}</select></label>
    <h4>In place of</h4>${g ? `<div class="target"><div><b>${esc(g.gta)}</b><p>${plural(g.items.length, 'colour')}${g.slot ? `, ${esc(g.slot)}` : ''}</p></div><button type="button" class="round small" data-do="target-off" aria-label="Take it off">${icon('x')}</button></div><p class="hint" style="margin-block-start:.5rem">When you send the piece, it goes onto this garment.</p>` : `<p class="hint">Pick the garment of the game that this piece takes the place of, or leave it open and place the piece in JUNKYARD.</p>`}
    <div class="btns"><button type="button" class="soft" data-do="target">${icon('arrow-right-left')}${g ? 'Another garment' : 'Pick a garment'}</button></div>
    ${S.target !== null ? `<div class="finder" style="margin-block-start:.625rem"><label class="search">${icon('search')}<input id="tq" type="search" value="${esc(S.target)}" placeholder="Search ${Who(p.who)}'s clothes" autocomplete="off" spellcheck="false"></label></div><div class="rows" id="trows">${targetRows(p)}</div>` : ''}
    <h3>The skin under it</h3><p class="hint">The game leaves out skin that clothes cover, so that it can't poke through.</p>
    ${!S.body?.regions ? `<div class="note">${icon('info')}<p>This needs ${Who(p.who)}'s body from your game. Connect it in JUNKYARD's Setup. Until then JUNKYARD works it out when you install.</p></div>` : S.choose ? `<p>Click the skin on the stage. <b style="color:var(--sg-sign-red-text)">Red</b> is left out while the piece is worn.</p><div class="btns"><button type="button" class="main" data-do="skin-keep">${icon('check')}Keep this</button><button type="button" class="soft" data-do="skin-auto">${icon('sparkles')}Work it out</button><button type="button" class="soft" data-do="skin-none">None</button><button type="button" class="soft" data-do="skin-stop">Cancel</button></div>`
      : `<div class="stack"><label class="check"><input type="checkbox" data-about="hide_skin" ${p.hide_skin ? 'checked' : ''}><span>Leave out the skin it covers</span></label></div>${p.hide_skin ? `<p class="hint">${by ? 'You chose the skin by hand.' : 'JUNKYARD works out which skin that is.'}</p><div class="btns"><button type="button" class="soft" data-do="skin">${icon('mouse-pointer-click')}Choose it by hand</button>${p.skin ? `<button type="button" class="soft" data-do="skin-reset">${icon('rotate-ccw')}Work it out by itself</button>` : ''}</div>` : ''}`}
    <h3>For ${Who(p.who === 'lucia' ? 'jason' : 'lucia')} too</h3><p class="hint">Makes a second project with this piece fitted to the other body.</p><button type="button" class="soft" data-do="other">${icon('arrow-left-right')}Make a version for ${Who(p.who === 'lucia' ? 'jason' : 'lucia')}</button>`;
}
function targetRows(p) {
  const q = S.target.toLowerCase().split(/\s+/).filter(Boolean), w = p.who === 'jason' ? 'J' : 'L', s = S.W.slots.indexOf(p.slot);
  const rows = S.W.garments.filter(g => g.w === w && g.m && (q.length ? q.every(x => g.t.includes(x)) : g.s === s)).slice(0, 40);
  return rows.map(g => `<button type="button" class="rowb" data-target="${esc(g.k)}"><span class="pic" style="--c:${g.c[0]?.[2] || '#8c899c'}">${shape(g.d)}</span><span><b>${esc(g.n)}</b><span class="sub">${esc(S.W.slots[g.s])}</span></span></button>`).join('') || `<p class="none">${q.length ? 'No garment matches.' : 'Choose a slot above, or search.'}</p>`;
}
function paneOptions(p) {
  return `<h3>Options</h3><p class="hint">Let whoever uses the mod choose: colours, prints, or parts to leave out. Make the piece look as the option should, then press "Add how it looks now".</p>
    ${p.groups.map(g => `<div class="group"><header><b>${esc(g.name)}</b><select data-group-type="${esc(g.name)}" aria-label="How many can be chosen"><option value="one" ${g.type === 'one' ? 'selected' : ''}>Choose one</option><option value="many" ${g.type === 'many' ? 'selected' : ''}>Any number</option></select><button type="button" class="round small" data-gdel="${esc(g.name)}" aria-label="Delete the group">${icon('trash-2')}</button></header>
      ${g.options.map(o => `<div class="optrow">${o.shot ? `<img class="shot" alt="" src="/api/picture.png?${new URLSearchParams({id: p.id, name: o.shot})}">` : ''}<label class="check"><input type="checkbox" data-start="${esc(o.name)}" data-group="${esc(g.name)}" ${(g.start.length ? g.start.includes(o.name) : g.type === 'one' && o === g.options[0]) ? 'checked' : ''} title="Chosen at first"><span>${esc(o.name)}${o.note ? `<small>${esc(o.note)}</small>` : ''}</span></label>${[['show', 'eye', 'Show it on the piece'], ['again', 'camera', 'Make it how the piece looks now'], ['rename', 'pencil', 'Name and note'], ['remove', 'x', 'Delete']].map(([d, i, t]) => `<button type="button" class="round small" data-odo="${d}" data-group="${esc(g.name)}" data-option="${esc(o.name)}" title="${t}" aria-label="${t}: ${esc(o.name)}">${icon(i, 's')}</button>`).join('')}</div>`).join('') || '<p class="hint">No options in it yet.</p>'}
      <div class="btns"><button type="button" class="soft" data-odo="add" data-group="${esc(g.name)}">${icon('plus')}Add how it looks now</button></div></div>`).join('')}
    <button type="button" class="soft" data-do="group">${icon('plus')}New group</button>`;
}
function panePack(p) {
  const f = (k, n, more = '', wide = '') => `<label class="field ${wide}">${n}<input type="text" data-about="${k}" value="${esc(p[k])}" ${more}></label>`;
  return `<h3>Cover</h3><div class="cover">${p.cover ? `<img alt="" src="/api/picture.png?${new URLSearchParams({id: p.id, name: p.cover})}">` : `<span>${icon('image')}</span>`}<div><p class="hint">Whoever opens the pack sees this first, with what you write below.</p><div class="btns"><button type="button" class="soft" data-do="cover">${icon('camera')}The stage now</button><button type="button" class="soft" data-do="cover-file">${icon('image')}A picture</button>${p.cover ? `<button type="button" class="soft" data-do="cover-none">None</button>` : ''}</div></div></div>
    <h3>About the mod</h3><div class="form">${f('name', 'Name', 'maxlength="120"', 'wide')}${f('author', 'Made by', 'maxlength="80"')}${f('version', 'Version', 'maxlength="20"')}${f('link', 'Link', 'maxlength="200" placeholder="https://"', 'wide')}<label class="field wide">Description<textarea data-about="note" rows="4" maxlength="1800">${esc(p.note)}</textarea></label></div>
    ${p.from_game ? `<div class="note">${icon('triangle-alert')}<p>This began as a garment of the game, so the files below hold Rockstar's model. It's meant for your own game. Think twice before you share it.</p></div>` : ''}
    <h3>Save</h3><div class="toolgrid"><a class="soft" download href="/api/export?id=${p.id}&kind=pack">${icon('package')}Mod pack (.junkpack)</a><a class="soft" download href="/api/export?id=${p.id}&kind=glb">${icon('box')}Model (.glb)</a><a class="soft" download href="/api/export?id=${p.id}&kind=glb&body=1">${icon('person-standing')}Model with the body (.glb)</a><a class="soft" download href="/api/export?id=${p.id}&kind=obj">${icon('shapes')}Plain shape (.obj)</a></div>
    <p class="hint" style="margin-block-start:.625rem">The pack holds the piece, its options and where it goes. Anyone with JUNKYARD can drop it into their window. To put several mods into one pack, send them to JUNKYARD and press "Save a pack" there.</p>
    <h3>Blender</h3><p class="hint">Opens the piece on ${Who(p.who)}'s body. In Blender, press N, then "Send to ViceTools" in the ViceTools tab, and it comes back here.</p><div class="btns"><button type="button" class="soft" data-do="blender">${icon('box')}Open in Blender</button><button type="button" class="soft" data-do="bring">${icon('file-up')}Bring in a model</button></div>
    <h3>The project</h3><div class="btns"><button type="button" class="soft" data-do="copy">${icon('copy')}Copy it</button><button type="button" class="soft danger" data-do="delete">${icon('trash-2')}Delete it</button></div>`;
}

// ---- the flat picture
let sheetLate = 0;
function drawSheet() {
  const c = $('#sheet'), x = now();
  if (!c || !x || !stage?.has(x.id)) return;
  const from = stage.canvas(x.id), side = Math.round(c.parentElement.clientWidth * Math.min(devicePixelRatio || 1, 2)) || 512;
  c.width = c.height = side;
  c.getContext('2d').drawImage(from, 0, 0, side, side);
  const l = $('#sheet-lines'), d = stage.data(x.id), key = x.mesh + side + S.noLines;
  if (l.dataset.key === key) return;
  l.dataset.key = key;
  l.width = l.height = side;
  if (S.noLines) return;
  const g = l.getContext('2d'), {uv, idx} = d, n = uv.length / 2, once = new Map();
  for (let i = 0; i < idx.length; i++) { const a = idx[i], b = idx[i % 3 === 2 ? i - 2 : i + 1], k = a < b ? a * n + b : b * n + a; once.set(k, (once.get(k) || 0) + 1); }
  const draw = (w, c, of) => { g.strokeStyle = c; g.lineWidth = w; g.beginPath(); for (const [k, m] of once) if (of(m)) { const a = Math.floor(k / n) * 2, b = k % n * 2; g.moveTo(uv[a] * side, uv[a + 1] * side); g.lineTo(uv[b] * side, uv[b + 1] * side); } g.stroke(); };
  if (once.size < 12000) draw(0.5, 'rgba(255,255,255,.2)', m => m > 1);
  draw(1.4, 'rgba(70,222,214,.9)', m => m === 1);
}
function swatches() {                                                          // small drawings of the fabrics, made with the page's own means
  const css = {plain: a => a, jersey: a => `repeating-linear-gradient(90deg, ${a} 0 3px, color-mix(in srgb, ${a} 92%, #000) 3px 4px)`, rib: a => `repeating-linear-gradient(90deg, ${a} 0 4px, color-mix(in srgb, ${a} 78%, #000) 4px 7px)`, denim: (a, b) => `repeating-linear-gradient(-48deg, ${a} 0 2px, color-mix(in srgb, ${a} 76%, ${b}) 2px 3px)`,
    canvas: a => `repeating-linear-gradient(0deg, rgb(0 0 0 / .09) 0 1px, transparent 1px 3px), repeating-linear-gradient(90deg, rgb(255 255 255 / .1) 0 1px, transparent 1px 3px), ${a}`, knit: a => `repeating-linear-gradient(60deg, transparent 0 4px, rgb(0 0 0 / .22) 4px 6px), repeating-linear-gradient(-60deg, transparent 0 4px, rgb(0 0 0 / .16) 4px 6px), ${a}`,
    leather: a => `radial-gradient(circle at 30% 20%, rgb(255 255 255 / .22), transparent 55%), ${a}`, satin: a => `linear-gradient(115deg, ${a} 10%, color-mix(in srgb, ${a} 60%, #fff) 42%, ${a} 62%, color-mix(in srgb, ${a} 70%, #000))`, stripes: (a, b) => `repeating-linear-gradient(0deg, ${a} 0 6px, ${b} 6px 12px)`, pinstripe: (a, b) => `repeating-linear-gradient(90deg, ${b} 0 1px, ${a} 1px 9px)`,
    plaid: (a, b) => `repeating-linear-gradient(0deg, color-mix(in srgb, ${b} 65%, transparent) 0 6px, transparent 6px 16px), repeating-linear-gradient(90deg, color-mix(in srgb, ${b} 65%, transparent) 0 6px, transparent 6px 16px), ${a}`, checks: (a, b) => `repeating-conic-gradient(${b} 0 25%, ${a} 0 50%) 0 / 16px 16px`, dots: (a, b) => `radial-gradient(circle, ${b} 2.5px, transparent 3px) 0 / 11px 11px, ${a}`,
    camo: (a, b) => `radial-gradient(ellipse 14px 8px at 25% 40%, ${b} 98%, transparent), radial-gradient(ellipse 12px 9px at 78% 65%, color-mix(in srgb, ${a} 55%, ${b}) 98%, transparent), radial-gradient(ellipse 9px 6px at 60% 15%, ${b} 98%, transparent), ${a}`, leopard: (a, b) => `radial-gradient(circle, color-mix(in srgb, ${a} 60%, ${b}) 2px, ${b} 2.5px 4px, transparent 4.5px) 0 / 13px 12px, ${a}`,
    tiedye: (a, b) => `repeating-conic-gradient(from 20deg at 45% 45%, ${a} 0 9%, ${b} 14% 23%, ${a} 28%)`, palms: (a, b) => `conic-gradient(from 200deg at 30% 60%, transparent 0 5%, ${b} 5% 8%, transparent 8% 13%, ${b} 13% 16%, transparent 16% 21%, ${b} 21% 24%, transparent 24%), conic-gradient(from 20deg at 75% 40%, transparent 0 5%, ${b} 5% 8%, transparent 8% 13%, ${b} 13% 16%, transparent 16%), ${a}`};
  const f = now()?.fabric;
  for (const el of document.querySelectorAll('[data-sw]')) { const y = S.st.fabrics.find(z => z[0] === el.dataset.sw), on = f?.kind === y[0]; el.style.background = (css[y[0]] || (a => a))(on ? f.a : y[2], on ? f.b : y[3]); }
}

// ---- tools
function drawTools() { $('#tools').innerHTML = TOOLS.map(t => t ? `<button type="button" data-tool="${t[0]}" aria-label="${t[1]}" aria-pressed="${S.tool === t[0]}">${icon(t[2])}</button>` : '<hr>').join(''); }
function drawOpts() {
  const el = $('#opts'), t = S.tool, b = S.brush, r = (k, n, lo, hi, st, v, u) => `<label>${n}<input type="range" data-brush="${k}" data-u="${u}" min="${lo}" max="${hi}" step="${st}" value="${v}"><output>${words(v, u)}</output></label>`;
  const mirror = `<label class="check"><input type="checkbox" data-brush="mirror" ${b.mirror ? 'checked' : ''}><span>Both sides</span></label>`, colour = `<label>Colour<input type="color" data-brush="colour" value="${b.colour}"></label>`;
  const size = r('radius', 'Size', 0.006, 0.25, 0.002, b.radius, 'cm');
  let h = '';
  if (S.cut) h = `<b>Which side goes?</b><button type="button" class="soft red" data-do="cut-red">Take the red side away</button><button type="button" class="soft teal" data-do="cut-teal">Take the blue side away</button><button type="button" class="soft" data-do="cut-off">Cancel</button>`;
  else if (t === 'grab') h = size + mirror;
  else if (t === 'push') h = size + r('strength', 'Strength', 0.05, 1, 0.05, b.strength, '%') + mirror;
  else if (t === 'smooth') h = size + r('strength', 'Strength', 0.05, 1, 0.05, b.strength, '%') + mirror;
  else if (t === 'erase') h = size + mirror + '<span>What you go over is cut away.</span>';
  else if (t === 'line') h = '<span>Drag a line across the piece to cut it there.</span>';
  else if (t === 'paint' && S.to) { const y = layerOf(partOf(S.to.part), S.to.layer); h = `<b>${S.to.way === 'add' ? 'Brush on' : 'Rub away'}: ${esc(y?.name || 'the layer')}</b>` + size + r('strength', 'Strength', 0.05, 1, 0.05, b.strength, '%') + r('soft', 'Softness', 0, 1, 0.05, b.soft, '%') + mirror + `<button type="button" class="soft" data-do="brush-done">${icon('check')}Done</button>`; }
  else if (t === 'paint') h = colour + size + r('strength', 'Strength', 0.05, 1, 0.05, b.strength, '%') + r('soft', 'Softness', 0, 1, 0.05, b.soft, '%') + mirror;
  else if (t === 'stamp') h = `<button type="button" class="soft" data-do="stamp">${icon('image')}${b.stampUrl ? 'Another picture' : 'Choose a picture'}</button>${b.stampUrl ? `<img class="thumb" alt="" src="${b.stampUrl}">` : ''}${size}${r('turn', 'Turn', -180, 180, 1, b.turn, '°')}${r('strength', 'Strength', 0.05, 1, 0.05, b.strength, '%')}`;
  else if (t === 'fill') h = colour + r('strength', 'Strength', 0.05, 1, 0.05, b.strength, '%') + '<span>Click a part to fill it.</span>';
  else if (t === 'pick') h = colour + '<span>Click a colour on the piece.</span>';
  el.innerHTML = h;
  el.hidden = !h;
}
function setTool(t) {
  if (t !== 'look' && (!S.p?.parts.length || S.choose)) { if (S.choose) toast('Finish choosing the skin first.'); return; }
  if (t !== 'look' && S.pose) { S.pose = ''; $('#v-pose').value = ''; $('#v-pose').classList.remove('on'); guard(sync)(); }
  if (S.cut) dropCut();
  if (S.bone) { stage?.heat(now()?.id, null); S.bone = ''; }
  if (Object.keys(S.move).length) { S.move = {}; guard(reshape)(); if (S.rtab === 'model') drawRight(); }
  if (t !== 'paint') S.to = null;
  if (S.found) lookFor('');
  S.tool = t;
  if (t === 'stamp' && S.brush.strength < 0.95 && !S.stamped) { S.brush.strength = 1; S.stamped = true; }
  stage?.tool(t);                                                               // it works on whichever part is under it
  stage?.set(S.to ? {...S.brush, colour: MARKER[S.to.way]} : S.brush);
  drawTools();
  drawOpts();
}
async function reshape() { const had = S.loaded.get(now()?.id); if (had) had.shape = ''; await sync(); }
function dropCut() { for (const c of S.cut.parts) stage.heat(c.id, null); S.cut = null; }
const keepCut = guard(async side => {
  const c = S.cut;
  dropCut();
  drawOpts();
  for (const y of c.parts) await act('/api/change', {do: 'cut', part: y.id, at: c.at, way: side === 'red' ? c.way : c.way.map(v => -v)}, {say: 'Cutting'});
});
const sendShape = guard(async (id, pos) => {
  const p = S.p, had = S.loaded.get(id), n = pos.length / 3;
  S.part = id;
  const run = async () => {
    const r = await api('/api/shape?' + new URLSearchParams({id: p.id, part: id}), pos.slice().buffer, true), x = r.project.parts.find(y => y.id === id);
    if (S.p?.id !== p.id) return;                                              // another project was opened meanwhile
    if (had && x?.points === n) had.shape = x.mesh + '|';                       // it is on the stage already
    await take(r.project);
  };
  line = line.then(run, run);
  await line;
});
function bake(id) {                                                            // a dye goes into the picture before it is painted on
  const x = partOf(id), l = x.look;
  if (!l.dye && !l.light) return false;
  const c = stage.canvas(id), g = c.getContext('2d'), d = g.getImageData(0, 0, c.width, c.height), a = d.data, top = Math.max(stage.data(id).top || 255, 70), dye = l.dye && [1, 3, 5].map(i => parseInt(l.dye.slice(i, i + 2), 16)), k = l.dye ? l.amount : 0, e = 2 ** (-1.6 * l.light);
  for (let i = 0; i < a.length; i += 4) {
    const lum = Math.min(((a[i] * 77 + a[i + 1] * 150 + a[i + 2] * 29) >> 8) / top, 1.25);
    for (let j = 0; j < 3; j++) { let v = a[i + j]; if (k) v = v * (1 - k) + Math.min(lum * dye[j], 255) * k; if (l.light) v = (v / 255) ** e * 255; a[i + j] = v; }
  }
  g.putImageData(d, 0, 0);
  x.look = {...l, dye: '', light: 0};
  stage.touched(id);
  stage.look(id, x.look);
  return true;
}
let baked = false;
const sendPaint = guard(async id => {
  const p = S.p, c = stage.canvas(id), was = baked;
  if (!c || !partOf(id)) { baked = false; return; }                            // deleted, or another project was opened, in the middle of the stroke
  const lay = !!partOf(id).layers, to = lay && S.tool === 'paint' && S.to?.part === id ? S.to : null;
  const more = lay ? {...(S.tool === 'paint' || S.tool === 'fill' ? {colour: to ? MARKER[to.way] : S.brush.colour} : {}), ...(was ? {baked: 1} : {}), ...(to ? {to: to.layer, way: to.way} : {})} : {};
  baked = false;
  const blob = await new Promise(ok => c.toBlob(ok, 'image/png'));
  const run = async () => {
    if (was && !lay) await api('/api/material', {id: p.id, part: id, look: {dye: '', light: 0}});
    const r = await api('/api/texture?' + new URLSearchParams({id: p.id, part: id, what: 'paint', ...more}), blob, true);
    while (S.stroking) await new Promise(ok => setTimeout(ok, 40));             // the next stroke is on its way: it goes on top of this one
    if (S.p?.id !== p.id) return;
    const had = S.loaded.get(id);
    if (had) had.picture = to ? '' : r.project.parts.find(y => y.id === id)?.picture;
    await take(r.project);
  };
  line = line.then(run, run);
  await line;
});
const EVENTS = {
  shaped: sendShape,
  erased: guard(async (id, gone_) => {
    S.part = id;
    const keep = new Uint8Array(Math.ceil(gone_.length / 8));
    let n = 0;
    for (let i = 0; i < gone_.length; i++) if (!gone_[i]) { keep[i >> 3] |= 1 << (i & 7); n++; }
    if (!n) { await reshape(); throw new Error('That would leave nothing of the part. To remove it, press Delete in the Model tab.'); }
    let s = '';
    for (let i = 0; i < keep.length; i += 8192) s += String.fromCharCode(...keep.subarray(i, i + 8192));
    await act('/api/change', {do: 'faces', part: id, keep: btoa(s)}, {say: 'Cutting'});
  }),
  painting: id => { S.stroking = true; S.part = id; if (S.to && S.to.part !== id) stopBrush(); if (bake(id)) baked = true; },
  painted: id => { S.stroking = false; sendPaint(id); clearTimeout(sheetLate); sheetLate = setTimeout(drawSheet, 60); },
  colour: c => { S.brush.colour = c; stage.set(S.brush); setTool('paint'); },
  picked: id => { S.part = id; drawRight(); },
  line: (x0, y0, x1, y1) => { const l = $('#cutline'), r = l.getBoundingClientRect(); l.classList.toggle('on', x0 !== undefined); if (x0 !== undefined) for (const [k, v] of [['x1', x0 - r.left], ['y1', y0 - r.top], ['x2', x1 - r.left], ['y2', y1 - r.top]]) $('line', l).setAttribute(k, v); },
  plane: (at, way) => {
    const rows = [];
    for (const x of S.p.parts) {
      if (!x.on) continue;
      const {pos} = stage.data(x.id), v = new Float32Array(pos.length / 3);
      let a = 0, b = 0;
      for (let i = 0; i < v.length; i++) { v[i] = (pos[i * 3] - at[0]) * way[0] + (pos[i * 3 + 1] - at[1]) * way[1] + (pos[i * 3 + 2] - at[2]) * way[2]; if (v[i] >= 0) a++; else b++; }
      if (a && b) { rows.push({id: x.id}); stage.heat(x.id, v, true); }
    }
    if (!rows.length) { toast('The line didn\'t go across the piece.'); return; }
    S.cut = {at, way, parts: rows};
    drawOpts();
  },
  region: (layer, r) => { if (!S.choose || layer > 1 || !r) return; const s = S.choose[layer]; if (s.has(r)) s.delete(r); else s.add(r); stage.regions(S.choose); },
};
const showBone = guard(async name => { const x = now(); S.bone = name; stage.heat(x.id, new Float32Array(await api('/api/weights.bin?' + new URLSearchParams({id: S.p.id, part: x.id, bone: name})))); });
function endChoose() { S.choose = null; stage?.regions(null); stage?.tool(S.tool); }

// ---- small windows
function ask({title, text = '', label = '', value = '', buttons = [['ok', 'OK', 'main']], html = ''}) {
  const d = $('#dlg');
  d.innerHTML = `<form class="dlg" method="dialog"><header><h2 id="dlg-t">${esc(title)}</h2><button type="button" class="round" data-close aria-label="Close">${icon('x')}</button></header>${text ? `<p>${esc(text)}</p>` : ''}${html}${label ? `<label class="field">${esc(label)}<input type="text" id="ask-v" value="${esc(value)}" maxlength="120"></label>` : ''}<div class="foot">${[...buttons].reverse().map(([k, n, c]) => `<button type="${k === 'ok' ? 'submit' : 'button'}" class="${c}" data-answer="${k}">${esc(n)}</button>`).join('')}</div></form>`;
  d.returnValue = '';
  d.showModal();
  $('#ask-v')?.select();
  return new Promise(ok => { d.addEventListener('close', () => ok(d.returnValue ? (label && d.returnValue === 'ok' ? $('#ask-v').value.trim() : d.returnValue) : null), {once: true}); });      // null: closed
}
const CREDITS = `<ul class="plain"><li><a href="https://github.com/NotHGM/save-garage">Based on Save Garage by NotHGM (https://github.com/NotHGM/save-garage)</a>: the wardrobe's garments, names, colours and codes, and the look of the window. A modified version, not the official Save Garage.</li>
  <li>JUNKYARD + ViceTools Features and Development by 3ˣ‿ˣSTYLE.</li>
  <li><a href="https://github.com/Boyley1996">Base UI inspiration by Boyley1996's LeonidaLabsSE (https://github.com/Boyley1996)</a></li>
  <li>The idea of a workshop beside a mod manager is that of <a href="https://github.com/TexTools/FFXIV_TexTools_UI">TexTools</a> and <a href="https://github.com/xivdev/Penumbra">Penumbra</a> for Final Fantasy XIV. None of their code is used, and they have no part in this.</li>
  <li><a href="https://github.com/0x000NULL/vicerpf">vicerpf</a> by 0x000NULL reads the game's models, and <a href="https://github.com/holdmysocks/SixNG">SixNG</a> by holdmysocks gives them their real colours. You download both yourself.</li>
  <li>How garments are built and hide the skin was found by <a href="https://github.com/FrosttysBots/VicePeds">VicePeds</a> (FrosttysBots) and SixNG.</li>
  <li>three.js, meshoptimizer (MIT), Archivo and Onest (SIL OFL 1.1), Lucide's icons (ISC).</li></ul>
  <p>ViceTools and JUNKYARD are free software under the GPL, version 3 or later, with no warranty. They aren't made or approved by Rockstar Games or Take-Two. No picture or model of the game is included.</p>`;

// ---- bringing models in
const newBatch = () => [...crypto.getRandomValues(new Uint8Array(6))].map(b => b.toString(16).padStart(2, '0')).join('');
async function upload(files) { const batch = newBatch(); for (const f of files) await api('/api/upload?' + new URLSearchParams({batch, name: f.path || f.name}), f, true); return batch; }
const isPic = f => /\.(png|jpe?g|webp|bmp|tga)$/i.test(f.name);
const bring = guard(async files => {
  files = [...files];
  if (!files.length) return;
  if (files.every(isPic)) { if (now()) { S.picFor = null; return replace(files[0]); } throw new Error('Open or make a piece first, then bring in its picture.'); }
  busy('Reading the file');
  const got = await api('/api/look', {batch: await upload(files), who: S.who});
  busy('');
  const good = got.meshes.filter(m => !m.body), here = S.p && S.p.who === S.who;
  const d = $('#dlg');
  d.innerHTML = `<form class="dlg" method="dialog"><header><h2 id="dlg-t">Bring in ${esc(got.name)}</h2><button type="button" class="round" data-close aria-label="Close">${icon('x')}</button></header>
    <div class="pickmesh">${got.meshes.map(m => `<div class="opt">${m.icon ? `<img class="shot" alt="" src="${m.icon}">` : ''}<label class="check"><input type="checkbox" name="mesh" value="${esc(m.mesh)}" ${m.body || m.variants.length && m !== good[0] ? '' : 'checked'}><span>${esc(m.name)}</span></label><span class="grow"></span>${m.variants.length > 1 ? `<select data-of="${esc(m.mesh)}" aria-label="Colour of ${esc(m.name)}">${m.variants.map(v => `<option value="${esc(v.id)}">${esc(v.name)}</option>`).join('')}</select>` : ''}<span class="mute">${plural(m.triangles, 'triangle')}</span></div>`).join('')}</div>
    <label class="field">Which body was it made for?<select name="how"><option value="auto">Find out by itself</option><option value="there">${Who(S.who)}'s: leave it exactly where it is</option><option value="fit">Another one: fit it to ${Who(S.who)}</option></select></label>
    <label class="field">Slot<select name="slot"><option value="">Choose later</option>${S.st.slots.map(n => `<option ${n === (good.length === 1 && good[0].slot) ? 'selected' : ''}>${esc(n)}</option>`).join('')}</select></label>
    <div class="foot">${here ? `<button type="button" class="soft" data-answer="here">Add to ${esc(S.p.name)}</button>` : ''}<button type="submit" class="main" data-answer="new">New project</button></div></form>`;
  d.returnValue = '';
  d.showModal();
  const to = await new Promise(ok => d.addEventListener('close', () => ok(d.returnValue), {once: true}));
  if (!to) return;
  const form = $('form', d), meshes = [...form.querySelectorAll('[name=mesh]:checked')].map(i => i.value), more = {path: got.path, meshes, how: form.how.value, slot: form.slot.value, colours: Object.fromEntries([...form.querySelectorAll('[data-of]')].map(i => [i.dataset.of, i.value]))};
  if (!meshes.length) throw new Error('Pick at least one mesh.');
  const r = to === 'here' ? await act('/api/import', more, {say: 'Fitting it'}) : await act('/api/new', {what: 'import', name: got.name, who: S.who, ...more}, {say: 'Fitting it'});
  if (r.how?.includes('fit')) toast(`It was made for another body, so it was fitted to ${Who(S.who)}.`, 'good');
});
const replace = guard(async f => {
  const x = now();
  let blob = f, what = {bump: 'bump', layer: 'layer', shape: 'mask'}[S.picFor] || 'file', layer = S.picFor && S.picFor !== 'bump' ? S.layer : '', name = '';
  if (what === 'file' && x.layers) {
    const v = await ask({title: 'Where should it go?', text: `${x.name} is painted in layers.`, buttons: [['layer', 'On top, as a layer', 'main'], ['file', 'In place of all layers', 'soft']]});
    if (!v) return;
    what = v;
  }
  if (what === 'layer' && !layer) name = f.name.replace(/\.\w+$/, '').replace(/[_-]+/g, ' ');
  if (!/\.tga$/i.test(f.name)) { const b = await createImageBitmap(f); if (Math.max(b.width, b.height) > 2048) toast(`Your picture was made smaller: 2048 pixels is the most the game's file holds.`); b.close(); }
  S.picFor = null;
  const r = await act('/api/texture?' + new URLSearchParams({id: S.p.id, part: x.id, what, ...(layer ? {layer} : {}), ...(name ? {name} : {})}), blob, {raw: true, say: 'Reading the picture'});
  if (r.layer) { S.layer = r.layer; drawRight(); }
});

// ---- what the buttons do
const OPS = {deflate: ['inflate', {by: -0.003}], inflate: ['inflate', {by: 0.003}], lighter: ['lighter', {share: 0.5}], thicken: ['thicken', {by: 0.002}], smooth: ['smooth', {rounds: 6}]};
const DO = {
  bring: () => $('#model-file').click(),
  pic: () => { S.picFor = null; $('#pic-file').click(); },
  cover: guard(async () => { await shot({what: 'cover'}, stage?.poster()); }),
  'cover-file': () => { S.picFor = 'cover'; $('#pic-file').click(); },
  'cover-none': guard(async () => { await shot({what: 'cover'}, ''); }),
  'relief-file': () => { S.picFor = 'bump'; $('#pic-file').click(); },
  relief: () => doing('/api/material', {part: now().id, relief: true}, {say: 'Making the relief'}),
  'brush-done': () => { S.to = null; setTool('look'); },
  stamp: () => { S.picFor = 'stamp'; $('#pic-file').click(); },
  more: () => { S.shown += 80; drawLeft(); },
  files: () => { S.files = {}; drawLeft(); findFiles(); },
  'files-off': () => { S.files = null; drawLeft(); },
  vrc: () => $('#link-pill').click(),
  again: guard(async () => { busy('Checking your game'); try { await state(true); S.who3d = ''; drawLeft(); await sync(); } finally { busy(''); } }),
  new: guard(async () => { const n = await ask({title: 'New project', label: 'Name', value: 'My piece'}); if (n) await act('/api/new', {what: 'empty', name: n, who: S.who}); }),
  copy: guard(async () => { const r = await api('/api/copy', {id: S.p.id}); S.st.projects = r.projects; await openProject(r.id); toast('This is the copy.', 'good'); }),
  delete: guard(async () => { if (await ask({title: `Delete ${S.p.name}?`, text: 'The project and its files are deleted. A mod you sent to JUNKYARD stays there.', buttons: [['yes', 'Delete it', 'soft danger'], ['', 'Keep it', 'soft']]}) !== 'yes') return; const id = S.p.id; await line; const r = await api('/api/delete', {id}); deleted.add(id); S.st.projects = r.projects; S.p = null; S.part = null; for (const id of stage.ids()) stage.remove(id); S.loaded.clear(); setTool('look'); drawBar(); drawLeft(); drawRight(); if (r.projects[0]) await openProject(r.projects[0].id); }),
  move: async () => { const m = S.move; S.move = {}; await doing('/api/change', {do: 'move', part: now().id, ...m}); },
  'move-off': () => { S.move = {}; guard(reshape)(); drawRight(); },
  bones: guard(async () => { if (S.bones) { S.bones = null; if (S.bone) stage.heat(now().id, null); S.bone = ''; } else S.bones = await api('/api/bones?' + new URLSearchParams({id: S.p.id, part: now().id})); drawRight(); }),
  target: () => { S.target = S.target === null ? '' : null; drawRight(); $('#tq')?.focus(); },
  'target-off': () => doing('/api/about', {garment: null}, {quiet: true}),
  skin: guard(async () => { setTool('look'); if (S.pose) { S.pose = ''; $('#v-pose').value = ''; await sync(); } busy('Working out what it covers'); const at = S.p.skin ? fromText(S.p.skin) : await api('/api/covered?id=' + S.p.id); busy(''); S.choose = {0: new Set(at[0] || []), 1: new Set(at[1] || [])}; stage.regions(S.choose); stage.tool('region'); drawRight(); }),
  'skin-auto': guard(async () => { busy('Working out what it covers'); const at = await api('/api/covered?id=' + S.p.id); busy(''); S.choose = {0: new Set(at[0]), 1: new Set(at[1])}; stage.regions(S.choose); }),
  'skin-none': () => { S.choose = {0: new Set(), 1: new Set()}; stage.regions(S.choose); },
  'skin-stop': () => { endChoose(); drawRight(); },
  'skin-keep': async () => { const c = {0: [...S.choose[0]], 1: [...S.choose[1]]}; endChoose(); await doing('/api/about', {skin: c}); },
  'skin-reset': () => doing('/api/about', {skin: null}, {quiet: true}),
  other: () => doing('/api/other-lead', {}, {say: 'Fitting it to the other body'}),
  group: guard(async () => { const n = await ask({title: 'New group', text: 'For example: Colour, Print, Extras.', label: 'Name', value: S.p.groups.length ? '' : 'Colour'}); if (n) await act('/api/options', {do: 'group', name: n}, {quiet: true}); }),
  blender: () => toBlender(),
  'cut-red': () => keepCut('red'), 'cut-teal': () => keepCut('teal'), 'cut-off': () => { dropCut(); drawOpts(); },
};
function fromText(t) { return t.split(':').map(h => { const out = []; for (let i = 0; i < 64; i += 2) { const b = parseInt(h.slice(i, i + 2), 16); for (let k = 0; k < 8; k++) if (b >> k & 1) out.push(i * 4 + k + 1); } return out; }); }
const findFiles = guard(async () => { const q = S.fq; const r = await api('/api/files?' + new URLSearchParams({q})); if (q === S.fq && S.files) { S.files = r; drawLeft(); } });
const blenderIs = () => ({windows: 'blender.exe', mac: 'Blender.app'}[S.st.system] || 'its program, blender');
const toBlender = guard(async () => {
  busy('Opening Blender');
  const r = await api('/api/blender', {id: S.p.id});
  busy('');
  if (r.open) { S.blending = true; toast('Blender is opening with your piece on the body. Press N there for the ViceTools tab.', 'good'); return; }
  const v = await ask({title: 'Where is Blender?', text: 'Blender (free, 3.6 or newer) isn\'t in its usual place. If you have it, paste the path of ' + blenderIs() + '.', label: blenderIs(), buttons: [['ok', 'Use this one', 'main'], ['get', 'Get Blender', 'soft']]});
  if (v === 'get') { await api('/api/open', {link: 'https://www.blender.org/download/'}); return; }
  if (v) { await api('/api/keep', {blender: v.replace(/^"|"$/g, '')}); await toBlender(); }
});
// ---- "Check my mod": what would go wrong in the game, and the button that puts it right
const LEVEL = {stop: ['circle-x', 'It would look broken'], warn: ['triangle-alert', 'Worth a look'], tip: ['info', 'Tip']};
const checkUp = guard(async (before = false) => {                               // before: it is about to be sent. -> true when it may go
  await line;
  busy('Looking it over');
  let r;
  try { r = await api('/api/check', {id: S.p.id}); } finally { busy(''); }
  const key = x => S.p.id + x.part + x.title, bad = r.rows.filter(x => x.level !== 'tip' && !S.okd.has(key(x)));
  S.checked = r.rows.some(x => x.level === 'stop') ? '' : S.p.id + S.p.changed;
  drawRail();
  if (before && !bad.length) return true;
  const d = $('#dlg'), n = k => r.rows.filter(x => x.level === k).length, many = S.p.parts.length > 1;
  const sum = n('stop') ? `${plural(n('stop'), 'thing')} would look broken in the game.` : n('warn') ? `${plural(n('warn'), 'thing')} worth a look before you send it.` : 'Nothing would go wrong in the game.';
  d.innerHTML = `<div class="dlg checkup"><header><h2 id="dlg-t">${before ? 'Before you send it' : n('stop') || n('warn') ? 'What I found' : 'Ready to send'}</h2><button type="button" class="round" data-close aria-label="Close">${icon('x')}</button></header><p>${sum}</p>
    <ul class="finds">${r.rows.map((x, i) => `<li class="${x.level}"><span title="${LEVEL[x.level][1]}">${icon(LEVEL[x.level][0])}</span><div><b>${esc(x.title)}</b>${many && x.name ? `<small>${esc(x.name)}</small>` : ''}<p>${esc(x.text)}</p>
      ${x.fix || x.go || x.pose ? `<div class="btns">${x.fix ? `<button type="button" class="soft" data-find="fix" data-i="${i}">${icon('wrench')}${esc(x.fix.label)}</button>` : ''}${x.pose ? `<button type="button" class="soft" data-find="pose" data-i="${i}">${icon('eye')}Show me</button>` : ''}${x.go ? `<button type="button" class="soft" data-find="go" data-i="${i}">${icon('arrow-right-left')}Take me there</button>` : ''}</div>` : ''}</div></li>`).join('')}</ul>
    ${r.fine.length ? `<p class="fine">${icon('circle-check')}${r.fine.map(esc).join('. ')}.</p>` : ''}
    <div class="foot"><button type="button" class="soft" data-find="close">${before ? 'Not yet' : 'Close'}</button><button type="button" class="main" data-find="send">${icon('send')}${before && bad.length ? 'Send it anyway' : 'Send to JUNKYARD'}</button></div></div>`;
  d.returnValue = '';
  if (!d.open) d.showModal();
  const said = await new Promise(ok => {
    const click = e => { const b = e.target.closest('[data-find]'); if (b) { e.stopPropagation(); done({do: b.dataset.find, x: r.rows[b.dataset.i]}); } }, shut = () => done(null);
    const done = v => { d.removeEventListener('click', click, true); d.removeEventListener('close', shut); ok(v); };
    d.addEventListener('click', click, true);
    d.addEventListener('close', shut);
  });
  if (!said || said.do === 'close') { if (d.open) d.close(''); return false; }
  if (said.do === 'fix') {
    S.part = said.x.part || S.part;
    const f = said.x.fix, was = d.querySelector(`[data-find=fix][data-i="${r.rows.indexOf(said.x)}"]`);
    if (was) { was.disabled = true; was.textContent = 'Working'; }
    try { await act(f.path, {part: said.x.part, ...f.body}); } catch (e) { toast(e.message, 'bad'); }
    return checkUp(before);                                                     // and look again
  }
  d.close('');
  if (said.do === 'send') { bad.forEach(x => S.okd.add(key(x))); if (before) return true; await send(true); return true; }
  if (said.x.part) S.part = said.x.part;
  if (said.do === 'go') setR(said.x.go);
  if (said.do === 'pose') { setTool('look'); const v = $('#v-pose'); v.value = said.x.pose; v.dispatchEvent(new Event('change', {bubbles: true})); }
  return false;
});
const send = guard(async (sure = false) => {
  await line;
  if (!sure && !await checkUp(true)) return;
  busy('Packing it for JUNKYARD');
  const r = await api('/api/send', {id: S.p.id});
  busy('');
  await moment('Sent', `"${S.p.name}" is on its way to JUNKYARD. ${S.p.garment ? `It takes the place of ${S.p.garment.gta}.` : 'Place it on a garment there.'}`, 2000);
  if (r.open) toast(S.p.garment ? `"${S.p.name}" is in JUNKYARD, in place of ${S.p.garment.gta}. Press Install there to get it into the game.` : `"${S.p.name}" is in JUNKYARD. Place it on a garment there, then install.`, 'good');
  else { toast('It is ready, and goes in when JUNKYARD opens. Opening it now.', 'good'); await api('/api/junkyard', {}); }
  if (r.unseen) toast('Your options decide how it looks there. How the piece looks now is none of them: press the camera beside an option to make it so.');
  state();
});
const undo = guard(async forward => { if (S.cut) dropCut(); S.move = {}; const r = await act('/api/undo', {forward}, {quiet: true}); drawOpts(); drawRight(); return r; });

// ---- the three pages: the library, the workshop and what works; and the way from an idea to the game
const lib = createLibrary({api, say, S, esc, icon, plural, shape, Who, everyone, work: {
  make: guard(async (g, code) => { S.who = g.w === 'J' ? 'jason' : 'lucia'; S.gopen = g.k; setMode('workshop'); S.ltab = 'game'; await openGarment(code); }),
  bring: () => { setMode('workshop'); S.ltab = 'make'; drawLeft(); $('#model-file').click(); },
  wear: guard(async id => {
    const p = (await everyone()).find(x => x.i === id), w = p.w === 'J' ? 'jason' : 'lucia';
    if (S.p && S.p.who !== w) { toast(`${p.n} has ${Who(w)}'s body, and "${S.p.name}" is made for ${Who(S.p.who)}. Open or start a piece for ${Who(w)} first.`, 'bad'); return; }
    S.who = w;
    setMode('workshop');
    drawLeft();
    await lead();
    await wear(id);
  })}});
let snow = '';
function zap() {   // from one page to the next, as a set changes its channel
  if (matchMedia('(prefers-reduced-motion: reduce)').matches || document.documentElement.classList.contains('simple')) return;
  if (!snow) {
    const c = Object.assign(document.createElement('canvas'), {width: 128, height: 128}), g = c.getContext('2d'), d = g.createImageData(128, 128);
    for (let i = 0; i < d.data.length; i += 4) { const v = 70 + Math.random() * 120; d.data.set([v, v, v, 255], i); }
    g.putImageData(d, 0, 0);
    snow = c.toDataURL();
  }
  const el = Object.assign(document.createElement('div'), {className: 'snow'});
  el.style.backgroundImage = `url(${snow})`;
  document.body.append(el);
  setTimeout(() => el.remove(), 380);
}
function setMode(m) {
  if (S.mode && S.mode !== m) zap();
  S.mode = m;
  for (const b of document.querySelectorAll('#modes [data-mode]')) b.setAttribute('aria-current', b.dataset.mode === m);
  $('#lib').hidden = m !== 'library';
  $('#learn').hidden = m !== 'learn';
  $('#desk').hidden = m !== 'workshop';
  for (const id of ['undo', 'redo', 'proj', 'link-pill', 'blender', 'check-btn', 'send-btn']) $('#' + id).hidden = m !== 'workshop';
  try { sessionStorage.setItem('vt-page', m); } catch { /* not kept */ }
  if (m !== 'workshop') lib.open(m);
}
const STEPS = [
  ['start', 'Start', p => !!p?.parts.length, () => { S.ltab = 'make'; drawLeft(); }],
  ['shape', 'Shape', p => !!p?.undo, () => setR('model')],
  ['paint', 'Paint', p => !!p?.parts.some(x => x.painted || x.look.dye || x.fabric), () => setR('picture')],
  ['wear', 'Wear', p => !!p?.garment, () => setR('wear')],
  ['pack', 'Details', p => !!(p?.cover || p?.author), () => setR('pack')],
  ['check', 'Check', p => !!p && S.checked === p.id + p.changed, () => $('#check-btn').click()],
  ['send', 'Send', p => !!p?.sent, () => $('#send-btn').click()]];
function drawRail() {
  const p = S.p, done = STEPS.map(x => x[2](p)), now = {model: 1, picture: 2, wear: 3, options: 4, pack: 4}[S.rtab];
  $('#rail').innerHTML = STEPS.map(([k, n], i) => `<li class="${done[i] ? 'past' : ''} ${i === (p?.parts.length ? now : 0) ? 'now' : ''}"><button type="button" data-step="${k}" title="${n}"><i>${done[i] ? icon('check') : i + 1}</i><span>${n}</span></button></li>`).join('');
}

// ---- events
let later = 0, due = null;
const soon = (f, ms = 160, key = '') => {                                       // once the slider rests. Another slider sends what the last one still had to say
  clearTimeout(later);
  const last = due;
  due = {f, key};
  later = setTimeout(() => { due = null; f(); }, ms);
  if (last && last.key !== key) last.f();
};
document.addEventListener('click', e => {
  const b = e.target.closest('button, a');
  if (!b) return;
  const d = b.dataset;
  if (b.tagName === 'A' && b.hasAttribute('download')) return;
  if (b.tagName === 'A') { e.preventDefault(); guard(api)('/api/open', {link: b.getAttribute('href')}); return; }
  if ('close' in d) { b.closest('dialog').close(''); return; }
  if (d.answer !== undefined) { e.preventDefault(); b.closest('dialog').close(d.answer); return; }
  if (d.copy) { navigator.clipboard.writeText(d.copy).then(() => toast(`Copied ${d.copy}`, 'good'), () => toast(`The key is ${d.copy}`)); return; }
  if (d.link) { guard(api)('/api/open', {link: d.link}); return; }
  if (d.mode) { setMode(d.mode); return; }
  if (d.step) { STEPS.find(x => x[0] === d.step)[3](); return; }
  if (S.mode !== 'workshop' && lib.click(b, d)) return;
  if (d.do) { DO[d.do]?.(); return; }
  if (d.ltab) { S.ltab = d.ltab; drawLeft(); }
  else if (d.rtab) setR(d.rtab);
  else if (d.who) { S.who = d.who; S.gopen = null; S.shown = 60; drawLeft(); if (!S.p) { S.who3d = ''; guard(lead)(); } }
  else if (d.kind) create(d.kind);
  else if (d.g) { S.gopen = S.gopen === d.g ? null : d.g; drawLeft(); }
  else if (d.open) openGarment(d.open);
  else if (d.file) doing('/api/new', {what: 'file', file: d.file}, {say: 'Reading it from your game'});
  else if (d.project) openProject(d.project);
  else if (d.tool) setTool(d.tool);
  else if (d.part) { S.part = d.part; S.bones = null; if (S.bone) for (const id of stage.ids()) stage.heat(id, null); S.bone = ''; if (Object.keys(S.move).length) { S.move = {}; S.loaded.forEach(x => { x.shape = ''; }); guard(sync)(); } drawRight(); }
  else if (d.eye) { const x = partOf(d.eye); doing('/api/material', {part: x.id, on: !x.on}, {quiet: true}); }
  else if (d.op) guard(async () => { const x = now(), [op, more] = OPS[d.op] || [d.op, {}]; if (op === 'delete' && S.p.parts.length === 1 && await ask({title: `Delete ${x.name}?`, text: 'It is the only part of this project. You can undo it.', buttons: [['yes', 'Delete it', 'soft danger'], ['', 'Keep it', 'soft']]}) !== 'yes') return; S.bones = null; await act('/api/change', {do: op, part: x.id, ...more}); })();
  else if (d.lay) LAY[d.lay](d.layer, d.v);
  else if (d.ladd) { if (d.ladd === 'picture') { S.picFor = 'layer'; S.layer = ''; $('#pic-file').click(); } else layers({do: 'add', ...LADD[d.ladd], ...(LADD[d.ladd].kind === 'fabric' ? {} : {set: {colour: S.brush.colour, ...LADD[d.ladd].set}})}); }
  else if (d.patSet) doing('/api/pattern', {part: now().id, sliders: {[d.patSet]: d.v}}, {say: 'Cutting the cloth'});
  else if (d.bone) { if (S.bone === d.bone) { S.bone = ''; stage.heat(now().id, null); } else showBone(d.bone); for (const y of document.querySelectorAll('[data-bone]')) y.setAttribute('aria-pressed', y.dataset.bone === S.bone); }
  else if (d.fabric) { const y = S.st.fabrics.find(z => z[0] === d.fabric); guard(async () => { if (now().painted && now().fabric && !await ask({title: 'Replace what you painted?', text: 'The fabric covers the whole part. You can undo it.', buttons: [['ok', 'Use the fabric', 'main'], ['', 'Keep my picture', 'soft']]})) return; await act('/api/fabric', {part: now().id, fabric: {kind: y[0], a: y[2], b: y[3], side: now().fabric?.side || 1024}}, {say: 'Weaving'}); })(); }
  else if (d.target) { const g = S.W.garments.find(x => x.k === d.target); S.target = null; doing('/api/about', {garment: {garment: g.k, gta: g.n, gta_model: g.m, items: g.c.map(c => c[0]), slot: S.W.slots[g.s]}, ...(S.p.slot ? {} : {slot: S.W.slots[g.s]})}, {quiet: true}); }
  else if (d.gdel) doing('/api/options', {do: 'remove_group', group: d.gdel}, {quiet: true});
  else if (d.odo) guard(async () => {
    let name = '';
    if (d.odo === 'add' || d.odo === 'rename') { name = await ask({title: d.odo === 'add' ? `New option in ${d.group}` : 'Rename the option', label: 'Name', value: d.option || ''}); if (!name) return; }
    const names = () => S.p.groups.find(g => g.name === d.group)?.options.map(x => x.name) || [], had = names();
    if (d.odo === 'rename') {
      const was = S.p.groups.find(g => g.name === d.group)?.options.find(x => x.name === d.option)?.note || '', note = await ask({title: name, text: 'A short note about it, if you like.', label: 'Note', value: was});
      if (note !== null && note !== was) await act('/api/options', {do: 'note', group: d.group, option: d.option, note}, {quiet: true});
      if (name === d.option) return;
    }
    await act('/api/options', {do: d.odo, group: d.group, option: d.option, name}, {quiet: true});
    const mine = d.odo === 'again' ? d.option : d.odo === 'add' && names().find(n => !had.includes(n));
    if (mine) await shot({what: 'option', group: d.group, option: mine}, stage?.still(512));   // its picture, for whoever chooses
    if (d.odo === 'again') toast(`"${d.option}" is how the piece looks now.`, 'good');
  })();
  else switch (b.id) {
    case 'undo': undo(false); break;
    case 'redo': undo(true); break;
    case 'send-btn': send(false); break;
    case 'check-btn': checkUp(false); break;
    case 'blender': toBlender(); break;
    case 'v-front': stage?.focus(false); break;
    case 'v-back': stage?.focus(true); break;
    case 'v-plain': case 'v-wire': { const v = b.getAttribute('aria-pressed') !== 'true'; b.setAttribute('aria-pressed', v); stage?.[{'v-plain': 'plain', 'v-wire': 'wire'}[b.id]](v); break; }
    case 'link-pill': guard(async () => { if (S.st.junkyard) { toast('JUNKYARD is open. What you send shows up there at once.'); return; } await api('/api/junkyard', {}); toast('Opening JUNKYARD.', 'good'); setTimeout(state, 4000); })(); break;
    case 'credits-open': { const x = $('#dlg'); x.innerHTML = `<div class="dlg"><header><h2 id="dlg-t">Credits</h2><button type="button" class="round" data-close aria-label="Close">${icon('x')}</button></header>${CREDITS}</div>`; x.showModal(); break; }
    case 'proj-menu': guard(async () => { const n = await ask({title: 'Rename the project', label: 'Name', value: S.p.name}); if (n && n !== S.p.name) await act('/api/about', {name: n}, {quiet: true}); })(); break;
  }
});
document.addEventListener('input', e => {
  const t = e.target, d = t.dataset;
  lastTouch = Date.now();
  if (t.type === 'range') { const o = t.closest('label')?.querySelector('output'); if (o) o.textContent = words(+t.value, d.u ?? ''); }
  if (S.mode !== 'workshop' && lib.input(t)) return;
  if (t.id === 'q') { S.q = t.value; S.shown = 60; soon(drawLeft, 120); }
  else if (t.id === 'fq') { S.fq = t.value; soon(findFiles, 250, 'fq'); }
  else if (t.id === 'tq') { S.target = t.value; $('#trows').innerHTML = targetRows(S.p); }
  else if (d.brush) { S.brush[d.brush] = t.type === 'checkbox' ? t.checked : t.type === 'range' ? +t.value : t.value; stage?.set(S.brush); }
  else if (d.pat) { const part = now()?.id, v = +t.value; if (part) soon(() => doing('/api/pattern', {part, sliders: {[d.pat]: v}}, {say: 'Cutting the cloth'}), 90, part + d.pat); }
  else if (d.mv) { const v = +t.value, base = d.mv.startsWith('s') ? 1 : 0; if (v === base) delete S.move[d.mv]; else S.move[d.mv] = v; previewMove(); const b = $('[data-do=move]'); if (b) b.disabled = !Object.keys(S.move).length; }
  else if (d.fab && t.type !== 'checkbox' && t.tagName !== 'SELECT') { const part = now()?.id, v = t.type === 'range' ? +t.value : t.value; if (part) soon(() => doing('/api/fabric', {part, fabric: {[d.fab]: v}}, {say: 'Weaving'}), 200, part + 'fab' + d.fab); }
  else if (d.lset && t.tagName !== 'SELECT') { const id = d.layer || S.layer, v = t.type === 'range' ? +t.value : t.value; soon(() => setLayer(id, {[d.lset]: v}, d.lset === 'colour' && !S.apart), 160, id + d.lset); }
  else if (d.lfab && t.tagName !== 'SELECT') { const id = S.layer, v = t.type === 'range' ? +t.value : t.value; soon(() => setLayer(id, {fabric: {[d.lfab]: v}}), 200, id + 'fab' + d.lfab); }
  else if (d.look && t.type !== 'checkbox') { const x = now(), v = t.type === 'range' ? +t.value : t.value; if (!x) return; x.look = {...x.look, [d.look]: v}; stage?.look(x.id, x.look); soon(() => doing('/api/material', {part: x.id, look: {[d.look]: v}}, {quiet: true}), 350, x.id + 'look' + d.look); }
});
document.addEventListener('change', e => {
  const t = e.target, d = t.dataset;
  if (t.id === 'slot') { S.slot = t.value; S.shown = 60; S.gopen = null; drawLeft(); }
  else if (t.id === 'v-model') wear(t.value);
  else if (t.id === 'v-pose') guard(async () => { if (t.value && S.tool !== 'look') { const v = t.value; setTool('look'); t.value = v; } S.pose = t.value; t.classList.toggle('on', !!t.value); busy('Moving'); try { await sync(); } finally { busy(''); } })();
  else if (t.id === 'lay-same') S.apart = !t.checked;
  else if (d.lset === 'where') setLayer(S.layer, {where: t.value});
  else if (d.lfab === 'kind') { const y = S.st.fabrics.find(z => z[0] === t.value); setLayer(S.layer, {fabric: {kind: y[0], ...(y[4] ? {b: y[3]} : {})}, name: y[1]}); }
  else if ((d.lset || d.lfab) && t.type === 'color') { t.dataset.done = 1; line.then(drawRight); }
  else if (t.id === 'sheet-uv') { S.noLines = !t.checked; drawSheet(); }
  else if (t.id === 'model-file') { const f = [...t.files]; t.value = ''; bring(f); }
  else if (t.id === 'pic-file') { const f = t.files[0]; t.value = ''; if (!f) return; if (S.picFor === 'cover') guard(shot)({what: 'cover'}, f); else if (S.picFor === 'stamp') guard(async () => { const b = await createImageBitmap(f); S.brush.stamp = b; S.picFor = null; if (S.brush.stampUrl) URL.revokeObjectURL(S.brush.stampUrl); S.brush.stampUrl = URL.createObjectURL(f); stage.set(S.brush); drawOpts(); })(); else replace(f); }
  else if (d.about) { const v = t.type === 'checkbox' ? t.checked : t.value; t.dataset.done = 1; doing('/api/about', {[d.about]: v}, {quiet: true}); }
  else if ('name' in d) { t.dataset.done = 1; doing('/api/material', {part: now().id, name: t.value}, {quiet: true}); }
  else if (d.fab && (t.type === 'checkbox' || t.tagName === 'SELECT')) doing('/api/fabric', {part: now().id, fabric: {[d.fab]: t.type === 'checkbox' ? t.checked : +t.value}}, {say: 'Weaving'});
  else if (d.look === 'dyed') doing('/api/material', {part: now().id, look: t.checked ? {dye: $('[data-look=dye]').value, amount: 1} : {dye: ''}}, {quiet: true});
  else if (d.look && t.type === 'checkbox') doing('/api/material', {part: now().id, look: {[d.look]: t.checked}}, {quiet: true});
  else if (d.groupType) doing('/api/options', {do: 'type', group: d.groupType, type: t.value}, {quiet: true});
  else if (d.start) doing('/api/options', {do: 'start', group: d.group, option: d.start, on: t.checked}, {quiet: true});
  else if (d.brush) drawOpts();
});
function previewMove() {                                                       // on the stage only, until it is kept
  const x = now(), p = x && stage?.data(x.id);
  if (!p) return;                                                              // not on the stage yet
  const m = {sx: 1, sy: 1, sz: 1, x: 0, y: 0, z: 0, rx: 0, ry: 0, rz: 0, ...S.move};
  p.home ??= p.pos.slice();
  if (p.homeFor !== x.mesh) { p.home = p.pos.slice(); p.homeFor = x.mesh; }
  const h = p.home, lo = [1e9, 1e9, 1e9], hi = [-1e9, -1e9, -1e9], rad = v => v * Math.PI / 180;
  for (let i = 0; i < h.length; i++) { const k = i % 3; if (h[i] < lo[k]) lo[k] = h[i]; if (h[i] > hi[k]) hi[k] = h[i]; }
  const mid = lo.map((v, k) => (v + hi[k]) / 2), [cx, sx, cy, sy, cz, sz] = [Math.cos(rad(m.rx)), Math.sin(rad(m.rx)), Math.cos(rad(m.ry)), Math.sin(rad(m.ry)), Math.cos(rad(m.rz)), Math.sin(rad(m.rz))];
  for (let i = 0; i < h.length; i += 3) {
    let a = (h[i] - mid[0]) * m.sx, b = (h[i + 1] - mid[1]) * m.sy, c = (h[i + 2] - mid[2]) * m.sz;
    [b, c] = [b * cx - c * sx, b * sx + c * cx];
    [a, c] = [a * cy + c * sy, -a * sy + c * cy];
    [a, b] = [a * cz - b * sz, a * sz + b * cz];
    p.pos[i] = a + mid[0] + m.x; p.pos[i + 1] = b + mid[1] + m.y; p.pos[i + 2] = c + mid[2] + m.z;
  }
  p.mesh.geometry.attributes.position.needsUpdate = true;
  p.mesh.geometry.boundingSphere = null;
  stage.redraw();
}
document.addEventListener('keydown', e => {
  if (e.target.matches('input:not([type=range]):not([type=checkbox]), textarea, select') || document.querySelector('dialog[open]')) return;
  const k = e.key.toLowerCase(), cmd = e.ctrlKey || e.metaKey;
  if (cmd && k === 'z') { e.preventDefault(); if (S.p?.undo || e.shiftKey) undo(e.shiftKey); }
  else if (cmd && k === 'y') { e.preventDefault(); if (S.p?.redo) undo(true); }
  else if (cmd || e.altKey) return;
  else if (/^\d$/.test(k)) { const t = TOOLS.filter(Boolean)[k === '0' ? 9 : k - 1]; if (t) setTool(t[0]); }
  else if (k === 'escape') { if (S.found) lookFor(''); else if (S.choose) DO['skin-stop'](); else setTool('look'); }
  else if (k === '[' || k === ']') { S.brush.radius = Math.min(0.25, Math.max(0.006, S.brush.radius * (k === ']' ? 1.2 : 1 / 1.2))); stage?.set(S.brush); drawOpts(); }
});
let over = 0;
const hasFiles = e => [...(e.dataTransfer?.types || [])].includes('Files');
addEventListener('dragenter', e => { if (hasFiles(e)) { over++; $('#over').hidden = false; } });
addEventListener('dragleave', e => { if (hasFiles(e) && --over <= 0) { over = 0; $('#over').hidden = true; } });
addEventListener('dragover', e => { if (hasFiles(e)) e.preventDefault(); });
addEventListener('drop', e => { if (!hasFiles(e)) return; e.preventDefault(); over = 0; $('#over').hidden = true; bring(e.dataTransfer.files); });

// ---- keeping up with JUNKYARD and Blender
async function state(again) { S.st = await api('/api/state' + (again ? '?again' : '')); drawBar(); return S.st; }
const wanted = guard(async w => {
  if (w?.project || w?.item) setMode('workshop');
  if (w?.project) { await state(); await openProject(w.project); }
  else if (w?.item) {
    const g = S.W.garments.find(x => x.k === w.item.g) || S.W.garments.find(x => x.c.some(c => c[0] === w.item.code));
    if (!g) { toast('That one isn\'t in the wardrobe\'s list. Look for its model with "Search the files" under Game clothes.'); return; }
    Object.assign(S, {ltab: 'game', who: g.w === 'J' ? 'jason' : 'lucia', gopen: g.k, q: g.n, slot: '', files: null});
    drawLeft();
    if (S.st.game.ready) await openGarment(g.c.some(c => c[0] === w.item.code) ? w.item.code : g.c[0][0]);
  }
});
async function ping() {
  let r;
  try { r = await (await fetch(PING)).json(); } catch { return gone(); }
  if (r.asked > S.asked) { S.asked = r.asked; wanted(r.wanted); }
  if (S.blending && S.p) { const b = await api('/api/blender?id=' + S.p.id).catch(() => null); if (b?.there) { const g = await doing('/api/from-blender', {}, {say: 'Taking it in from Blender'}); if (g?.got) toast(`${plural(g.got, 'part')} came back from Blender.`, 'good'); } }
}
(async () => {
  addEventListener('pagehide', () => { fetch('/api/bye', {method: 'POST', keepalive: true, headers: {'X-JUNKYARD': '1'}, body: JSON.stringify({page: WINDOW})}).catch(() => {}); });
  addEventListener('pageshow', e => { if (e.persisted) location.reload(); else fetch(PING).catch(() => {}); });
  setInterval(ping, 3000);
  addEventListener('focus', () => { ping(); state().catch(() => {}); });
  $('#icons').innerHTML = await (await fetch('icons.svg')).text() + await (await fetch('tools.svg')).text();
  const [w] = await Promise.all([fetch('wardrobe.json').then(r => r.json()), state()]);
  S.W = w;
  for (const g of w.garments) g.t = ` ${g.n} ${g.o || ''} ${w.slots[g.s]} ${g.m || ''} ${g.c.map(c => c[0] + ' ' + c[1]).join(' ')}`.toLowerCase();
  stage = createStage($('#view'), EVENTS);
  if (!stage) $('#no3d').hidden = false;
  S.model = S.st.kept.model || (S.st.game.six ? 'lead' : 'plain');
  if (S.model.includes('/')) await everyone();
  drawTools();
  drawBar();
  drawLeft();
  drawRight();
  let page = '';
  try { page = sessionStorage.getItem('vt-page') || ''; } catch { /* not kept */ }
  setMode(S.st.wanted?.project || S.st.wanted?.item ? 'workshop' : ['library', 'workshop', 'learn'].includes(page) ? page : 'library');
  await lead();
  S.asked = S.st.asked;
  if (S.st.wanted?.project || S.st.wanted?.item) { await wanted(S.st.wanted); return; }
  let last = '';
  try { last = localStorage.getItem('vt-project') || ''; } catch { /* not kept */ }
  const p = S.st.projects.find(x => x.id === (last || S.st.kept.last)) || null;
  if (p) await openProject(p.id);
})().catch(e => toast(e.message, 'bad')).finally(() => window.WHATSNEW?.ready());
addEventListener('news-go', e => setMode(e.detail));
