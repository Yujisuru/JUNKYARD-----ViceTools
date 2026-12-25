// JUNKYARD - GPL-3.0-or-later. Mod packs: the page that shows what is in one before anything is added, the page that makes one, and the options of a mod.
export function createPacks({$, S, api, esc, icon, plural, Who, toast, guard, askFor, newBatch, browseFile, view, busyNow, picFor, modOf, setOf, picked, modSwaps, collName, openOutfit, after}) {
  const box = $('#pack');
  const mb = n => n < 1e6 ? `${Math.max(1, Math.round(n / 1e3))} KB` : n < 1e9 ? `${(n / 1e6).toFixed(n < 1e7 ? 1 : 0)} MB` : `${(n / 1e9).toFixed(1)} GB`;
  const by = (...x) => x.filter(Boolean).map(esc).join(' <i>·</i> ');
  const head = (id, title) => `<header><h2 id="pack-t">${title}</h2><button type="button" class="round" ${id} aria-label="Close">${icon('x')}</button></header>`;
  let L = null, M = null;                                                      // the pack that is being looked at; the one that is being made

  // ---- pictures: from the stage or a file into the player's own, by name
  const kept = new Map();
  async function keep(url) {
    if (!url) return '';
    if (!kept.has(url)) {
      const batch = newBatch();
      await api('/api/upload?' + new URLSearchParams({batch, name: 'shot.webp'}), await (await fetch(url)).blob(), true);
      kept.set(url, (await api('/api/picture', {batch})).picture);
    }
    return kept.get(url);
  }
  const still = async () => { for (let i = 0; i < 200 && busyNow(); i++) await new Promise(r => setTimeout(r, 100)); };
  async function stagePicture(id) { await still(); return keep(view()?.snap(k => JSON.parse(k)[0] === id) || ''); }
  const own = n => '/api/shot?' + new URLSearchParams({n});

  // ---- an option as a tile: its picture, else its colour
  const tile = (x, on, many, data, src) => `<button type="button" class="pk-opt" ${data} ${many ? '' : 'role="radio"'} ${many ? `aria-pressed="${on}"` : `aria-checked="${on}" aria-pressed="${on}"`} ${x.note ? `title="${esc(x.note)}"` : ''}>
    <span class="pk-pic" ${x.dye && !src ? `style="background:${esc(x.dye)}"` : ''}>${src ? `<img alt="" loading="lazy" src="${src}">` : x.dye ? '' : icon('shirt')}${on ? `<em>${icon('check', 's')}</em>` : ''}</span><b>${esc(x.name)}</b>${x.note ? `<small>${esc(x.note)}</small>` : ''}</button>`;
  const colour = x => Object.values(x.materials || {}).find(e => e.dye)?.dye;
  function groupTiles(o) {                                                     // on a mod's Settings page
    return (o.groups || []).filter(g => g.options.length).map(g => {
      const on = picked(o, g), many = g.type === 'many', all = g.options.some(x => x.shot);
      return `<h4>${esc(g.name)} <small>${many ? 'any number' : `one of ${g.options.length}`}</small></h4>` + (all ? `<div class="pk-opts" role="${many ? 'group' : 'radiogroup'}" aria-label="${esc(g.name)}">${g.options.map(x => tile({...x, dye: colour(x)}, on.includes(x.name), many, `data-group="${esc(g.name)}" data-option="${esc(x.name)}"`, x.shot ? own(x.shot) : '')).join('')}</div>`
        : `<div class="chips" role="${many ? 'group' : 'radiogroup'}" aria-label="${esc(g.name)}">${g.options.map(x => `<button type="button" class="chip" ${many ? '' : 'role="radio"'} data-group="${esc(g.name)}" data-option="${esc(x.name)}" ${x.note ? `title="${esc(x.note)}"` : ''} aria-pressed="${on.includes(x.name)}" ${many ? '' : `aria-checked="${on.includes(x.name)}"`}>${colour(x) ? `<i class="dot-c" style="background:${esc(colour(x))}"></i>` : ''}${esc(x.name)}</button>`).join('')}</div>`);
    }).join('');
  }

  // ---- looking at a pack before it goes in
  function open(p) {
    L = {...p, into: p.mods.length > 1 ? 'new' : '', pick: p.mods.map(m => ({on: !!m.from, off: new Set(), options: Object.fromEntries(m.groups.map(g => [g.name, [...g.start]]))}))};
    draw();
    if (!box.open) box.showModal();
    return new Promise(done => { L.done = done; });
  }
  const FROM = {pack: 'Its files come with the pack', here: 'You have this outfit already', own: 'Uses your own copy'};
  const count = () => L.pick.filter(p => p.on).length;
  function draw() {
    const pic = n => `/api/pack/picture?${new URLSearchParams({t: L.t, n})}`, keepAt = $('.pk-body', box)?.scrollTop || 0;
    const some = L.mods.flatMap(m => m.swaps.map(s => s.shot)).filter(Boolean).slice(0, 4), one = L.mods.length === 1 ? L.mods[0] : null;
    const cover = L.cover ? `<div class="pk-cover"><img alt="" src="${pic(L.cover)}"></div>` : some.length ? `<div class="pk-cover ${some.length > 1 ? 'four' : ''}">${some.map(n => `<img alt="" src="${pic(n)}">`).join('')}</div>` : '';
    box.innerHTML = `<div class="dlg pk">${head('data-pk="close"', esc(L.name))}<div class="pk-body">
      <div class="pk-head ${cover ? '' : 'bare'}">${cover}<div><p class="pk-by">${by(L.author && 'by ' + L.author, L.version && (/^\d/.test(L.version) ? 'version ' : '') + L.version, plural(L.mods.length, 'mod'), mb(L.size))}</p>${L.note ? `<p class="pk-note">${esc(L.note)}</p>` : '<p class="hint">Whoever made this pack wrote nothing about it.</p>'}
        <p class="hint">Nothing is added yet. Take the tick away from what you don't want.</p>${L.mods.length > 3 ? '<div class="btns"><button type="button" class="chip" data-pk="all">Tick all</button><button type="button" class="chip" data-pk="none">Tick none</button></div>' : ''}</div></div>
      ${L.mods.map((m, i) => {
        const p = L.pick[i];
        return `<section class="pk-mod ${p.on ? '' : 'offed'}"><header><label class="check"><input type="checkbox" data-pk-mod="${i}" ${p.on ? 'checked' : ''} ${m.from ? '' : 'disabled'}><span>${esc(one ? 'Add this mod' : m.name)}</span></label><span class="mute">${by(!one && m.author && m.author !== L.author && 'by ' + m.author, FROM[m.from], m.update && `changes the "${m.update}" you have`, m.again && 'you have a mod of this name: this makes a second one')}</span></header>
          ${!one && m.note && m.note !== L.note ? `<p class="hint">${esc(m.note)}</p>` : ''}
          ${m.from ? '' : `<div class="note">${icon('triangle-alert')}<div><p>This one is for the outfit <b>${esc(m.file)}</b>, which isn't in the pack. Get that outfit from its creator, then show JUNKYARD your copy.</p><div class="btns"><button type="button" class="soft" data-pk-own="${i}">${icon('folder-open')}Choose my copy</button></div></div></div>`}
          ${m.swaps.length ? `<div class="pk-pieces">${m.swaps.map((s, j) => `<label class="pk-piece ${p.on && !p.off.has(j) ? '' : 'offed'}"><input type="checkbox" data-pk-swap="${i}" data-j="${j}" ${p.off.has(j) ? '' : 'checked'} ${p.on ? '' : 'disabled'} aria-label="Add ${esc(s.piece)}"><span class="pk-pic">${s.shot ? `<img alt="" loading="lazy" src="${pic(s.shot)}">` : icon('shirt')}</span><span><b>${esc(s.piece)}</b><small>${esc(s.gta ? `in place of ${s.gta}` : s.slot)}</small><small>${Who(s.who)}</small></span></label>`).join('')}</div>` : '<p class="hint">Its pieces aren\'t placed on garments yet: you do that after adding it.</p>'}
          ${p.on ? m.groups.map(g => `<h4>${esc(g.name)} <small>${g.type === 'many' ? 'any number' : 'choose one'}</small></h4><div class="pk-opts" role="${g.type === 'many' ? 'group' : 'radiogroup'}" aria-label="${esc(g.name)}">${g.options.map(x => tile({...x, dye: x.swatch.dye}, p.options[g.name].includes(x.name), g.type === 'many', `data-pk-opt="${i}" data-g-name="${esc(g.name)}" data-o-name="${esc(x.name)}"`, x.shot ? pic(x.shot) : x.swatch.picture ? pic(x.swatch.picture) : '')).join('')}</div>`).join('') : ''}</section>`;
      }).join('')}</div>
      <div class="foot"><label class="pk-into">Add to <select id="pk-into"><option value="" ${L.into ? '' : 'selected'}>${esc(collName())} (in use)</option><option value="new" ${L.into ? 'selected' : ''}>a new collection, "${esc(L.name)}"</option></select></label><span class="grow"></span><button type="button" class="soft" data-pk="close">Cancel</button>
      <button type="button" class="main" data-pk="add" ${count() ? '' : 'disabled'}>${icon('plus')}${one ? 'Add it' : count() ? `Add ${plural(count(), 'mod')}` : 'Nothing ticked'}</button></div></div>`;
    $('.pk-body', box).scrollTop = keepAt;
  }
  const close = got => { const l = L; L = null; M = null; if (box.open) box.close(); if (l) { if (!got) api('/api/pack/close', {t: l.t}).catch(() => {}); l.done?.(got || null); } };
  const add = guard(async b => {
    b.disabled = true;
    try {
      const got = await api('/api/pack/add', {t: L.t, into: L.into, mods: L.pick.map(p => p.on ? {off: [...p.off], options: p.options} : null)});
      close(got);
    } catch (e) { b.disabled = false; throw e; }
  });
  const ownCopy = guard(async i => {
    const got = await browseFile('outfit');
    if (!got) return;
    const n = await api('/api/pack/own', {t: L.t, i, ...got});
    const was = L.mods.map(m => m.from);
    L.mods = n.mods;
    n.mods.forEach((m, j) => { if (m.from && !was[j]) L.pick[j].on = true; });
    draw();
    toast('That is the right outfit.', 'good');
  });

  // ---- making a pack
  const NEEDS = {terms: 'most Booth terms and many Sims creators don\'t allow passing an outfit on, changed or not. Only share the pack if you made the outfit or its terms allow it.', cyber: 'Cyberpunk 2077 mods have permissions of their own on Nexus Mods, and CD Projekt Red asks to be asked before anything goes into another game. Only share these files if you made the mod and have that permission.', game: 'it began as a garment of the game, so its file holds Rockstar\'s model. Keep such a pack for yourself.'};
  const needs = o => o.from_game ? 'game' : o.vt ? '' : o.game === 'cyber' || /\.archive$/i.test(o.path) ? 'cyber' : 'terms';
  function make(of, id = '') {
    const had = (of === 'mod' ? modOf(id)?.pack : S.st.pack) || {}, o = modOf(id), before = new Map((had.mods || []).map(m => [m.id, m]));
    const rows = of === 'mod' ? [o] : [...S.st.outfits].filter(x => !x.missing).sort((a, b) => (modSwaps(b.id).length > 0) - (modSwaps(a.id).length > 0) || a.name.localeCompare(b.name));
    if (!rows.length) { toast('Import an outfit first.'); return; }
    M = {of, name: had.name || (o ? o.name : collName()), author: had.author || o?.author || lastAuthor(), note: had.note || o?.note || '', version: had.version || o?.modversion || '1.0', cover: had.cover || '',
      rows: rows.map(x => ({o: x, on: of === 'mod' || (before.size ? before.has(x.id) : x.set.on && !!modSwaps(x.id).length), files: before.get(x.id)?.files ?? needs(x) === ''}))};
    drawMake();
    if (!box.open) box.showModal();
  }
  const lastAuthor = () => { try { return localStorage.getItem('v2g-author') || ''; } catch { return ''; } };
  function drawMake() {
    const keepAt = $('.pk-body', box)?.scrollTop || 0, f = (k, n, more = '', wide = '') => `<label class="field ${wide}">${n}<input type="text" data-mk="${k}" value="${esc(M[k])}" ${more}></label>`;
    const on = M.rows.filter(r => r.on), risky = on.filter(r => r.files && needs(r.o)), left = on.filter(r => !r.files), list = l => l.map(r => esc(r.o.name)).join(', ');
    box.innerHTML = `<div class="dlg pk">${head('data-pk="close"', M.of === 'mod' ? 'Save this mod as a pack' : 'Save a pack')}<div class="pk-body">
      <div class="pk-head"><div><div class="pk-cover ${M.cover ? '' : 'none'}">${M.cover ? `<img alt="" src="${own(M.cover)}">` : `<span>${icon('image')}Cover</span>`}</div><div class="btns"><button type="button" class="chip" data-pk="cover-stage" title="A picture of what the stage shows now">${icon('camera', 's')}The stage</button><button type="button" class="chip" data-pk="cover-file">${icon('image', 's')}A picture</button>${M.cover ? `<button type="button" class="chip" data-pk="cover-none">None</button>` : ''}</div></div>
        <div class="form">${f('name', 'Name', 'maxlength="120"', 'wide')}${f('author', 'Made by', 'maxlength="80"')}${f('version', 'Version', 'maxlength="20"')}<label class="field wide">Description<textarea data-mk="note" rows="5" maxlength="2000" placeholder="What it is, and what goes with it">${esc(M.note)}</textarea></label></div></div>
      ${M.of === 'mod' ? '' : `<h4>Mods in it <small>from "${esc(collName())}"</small></h4>`}
      ${M.rows.map((r, i) => `<div class="opt pk-row ${r.on ? '' : 'offed'}">${M.of === 'mod' ? '' : `<label class="check"><input type="checkbox" data-mk-on="${i}" ${r.on ? 'checked' : ''} aria-label="Put ${esc(r.o.name)} in the pack"></label>`}<div style="flex:1;min-inline-size:0"><b>${esc(r.o.name)}</b><p>${by(modSwaps(r.o.id).length ? `${plural(modSwaps(r.o.id).length, 'piece')} placed` : 'nothing placed yet', (r.o.groups || []).length && plural(r.o.groups.length, 'group') + ' of options')}</p></div><label class="check"><input type="checkbox" data-mk-files="${i}" ${r.files ? 'checked' : ''} ${r.on ? '' : 'disabled'}><span>With its files</span></label></div>`).join('')}
      ${risky.length ? `<div class="note bad">${icon('triangle-alert')}<p>${[...new Set(risky.map(r => needs(r.o)))].map(k => `<b>${list(risky.filter(r => needs(r.o) === k))}:</b> ${NEEDS[k]}`).join('<br>')}</p></div>` : ''}
      ${left.length ? `<div class="note">${icon('info')}<p>Whoever opens it needs their own copy of ${[...new Set(left.map(r => `"${r.o.path.split(/[\\/]/).pop()}"`))].map(esc).join(', ')}. The pack tells them so.</p></div>` : ''}</div>
      <div class="foot"><span class="mute" id="mk-x"></span><span class="grow"></span><button type="button" class="soft" data-pk="close">Cancel</button><button type="button" class="main" data-pk="save" ${on.length ? '' : 'disabled'}>${icon('file-down')}Save the pack</button></div></div>`;
    $('.pk-body', box).scrollTop = keepAt;
  }
  const save = guard(async b => {
    const m = M, on = m.rows.filter(r => r.on), say = t => { const x = $('#mk-x', box); if (x) x.textContent = t; };
    b.disabled = true;
    try {
      const shots = {}, rows = on.flatMap(r => modSwaps(r.o.id)).slice(0, 120);
      for (const [n, s] of rows.entries()) {                                   // a small picture of every piece, for whoever opens it
        if (M !== m) return;
        say(`Taking pictures, ${n + 1} of ${rows.length}`);
        try { const p = await keep(await picFor(s)); if (p) shots[s.id] = p; } catch { /* that piece goes without */ }
      }
      say('Writing the pack');
      const got = await api('/api/pack/make', {of: m.of, name: m.name, author: m.author, note: m.note, version: m.version, cover: m.cover, shots, mods: on.map(r => ({id: r.o.id, files: r.files}))});
      try { localStorage.setItem('v2g-author', m.author); } catch { /* not kept */ }
      if (M !== m) return;
      Object.assign(document.createElement('a'), {download: got.name, href: '/api/pack/file?t=' + got.t}).click();
      close();
      toast(`${got.name}, ${mb(got.size)}. Your browser or JUNKYARD's window saves it to your downloads.`, 'good');
      await after();
    } finally { b.disabled = false; say(''); }
  });
  const coverFile = guard(async () => {
    const got = await browseFile('picture');
    if (got && M) { M.cover = (await api('/api/picture', got)).picture; drawMake(); }
  });
  const coverStage = guard(async () => { await still(); const n = await keep(view()?.stage() || ''); if (n && M) { M.cover = n; drawMake(); } });

  // ---- the options of a mod
  function editor(o) {
    const act = (d, i, t, g, x) => `<button type="button" class="round small" data-op="${d}" data-g="${esc(g.name)}" data-x="${esc(x?.name || '')}" title="${t}" aria-label="${t}${x ? ': ' + esc(x.name) : ''}">${icon(i, 's')}</button>`;
    return `<p class="hint">Let whoever uses this mod choose: colours, prints, parts to leave out. Make it look as the option should, under Settings and Edit. Then come back and press "Add how it looks now".</p>
      ${o.vt ? `<div class="note">${icon('info')}<p>This mod comes from ViceTools. When it is sent from there again, its options there take the place of these.</p></div>` : ''}
      ${(o.groups || []).map(g => { const on = picked(o, g); return `<div class="group"><header><b>${esc(g.name)}</b><select data-op-type="${esc(g.name)}" aria-label="How many can be chosen"><option value="one" ${g.type === 'one' ? 'selected' : ''}>Choose one</option><option value="many" ${g.type === 'many' ? 'selected' : ''}>Any number</option></select>${act('rename_group', 'pencil', 'Rename the group', g)}${act('remove_group', 'trash-2', 'Delete the group', g)}</header>
        ${g.options.map(x => `<div class="optrow pk-edit ${on.includes(x.name) ? 'on' : ''}"><button type="button" class="pk-pic" data-group="${esc(g.name)}" data-option="${esc(x.name)}" aria-pressed="${on.includes(x.name)}" title="Show it" aria-label="Show ${esc(x.name)}" ${colour(x) && !x.shot ? `style="background:${esc(colour(x))}"` : ''}>${x.shot ? `<img alt="" src="${own(x.shot)}">` : colour(x) ? '' : icon('shirt')}</button><div><b>${esc(x.name)}</b><small>${x.note ? esc(x.note) : on.includes(x.name) ? 'on the stage now' : ''}</small><label class="check"><input type="checkbox" data-op-start="${esc(x.name)}" data-g="${esc(g.name)}" ${g.start.includes(x.name) ? 'checked' : ''}><span>Chosen at first</span></label></div>
          <div class="pk-acts">${act('again', 'refresh-cw', 'Make it how the mod looks now', g, x)}${act('shot', 'camera', 'Take its picture from the stage', g, x)}${act('shot-file', 'image', 'Choose its picture', g, x)}${act('rename', 'pencil', 'Name and note', g, x)}${act('remove', 'x', 'Delete', g, x)}</div></div>`).join('') || '<p class="hint">No options in it yet.</p>'}
        <div class="btns"><button type="button" class="soft" data-op="add" data-g="${esc(g.name)}">${icon('plus')}Add how it looks now</button><button type="button" class="soft" data-op="plain" data-g="${esc(g.name)}" title="An option that changes nothing">Add the original</button></div></div>`; }).join('')}
      <div class="btns"><button type="button" class="${(o.groups || []).length ? 'soft' : 'main'}" data-op="group">${icon('plus')}New group</button>${(o.groups || []).some(g => g.options.length) ? `<button type="button" class="soft" data-pk="make-mod">${icon('package')}Save it as a pack</button>` : ''}</div>`;
  }
  const options = async (id, d) => { S.st = await api('/api/options', {id, ...d}); await openOutfit(id, true); };
  const editOption = guard(async (what, gName, xName) => {
    const id = S.outfit, o = modOf(id), g = o.groups?.find(x => x.name === gName), x = g?.options.find(y => y.name === xName);
    if (what === 'group') {
      const got = await askFor({title: 'New group', text: 'For example: Colour, Print, Extras.', label: 'Name', value: (o.groups || []).length ? '' : 'Colour', ok: 'Choose one of them', buttons: '<button type="button" class="soft" data-ask="many">Any number of them</button>'});
      if (got.did && got.text) await options(id, {do: 'group', name: got.text, type: got.did === 'many' ? 'many' : 'one'});
    } else if (what === 'add' || what === 'plain') {
      const got = await askFor({title: `New option in ${gName}`, text: what === 'plain' ? 'An option that changes nothing.' : '', label: 'Name', value: what === 'plain' ? 'Original' : '', ok: 'Add'});
      if (got.did !== 'ok') return;
      const had = g.options.map(y => y.name);
      await options(id, {do: 'add', group: gName, name: got.text, plain: what === 'plain'});
      const now = modOf(id).groups.find(y => y.name === gName), mine = now.options.find(y => !had.includes(y.name))?.name;
      if (mine && picked(modOf(id), now).includes(mine)) { const shot = await stagePicture(id); if (shot && S.outfit === id) await options(id, {do: 'shot', group: gName, option: mine, shot}); }
      toast(what === 'plain' ? `"${mine}" is an option now.` : `"${mine}" is an option now, and it is on the stage. Change something for the next one.`, 'good');
    } else if (what === 'again') {
      await options(id, {do: 'again', group: gName, option: xName, shot: await stagePicture(id)});
      toast(`"${xName}" is how the mod looks now.`, 'good');
    } else if (what === 'shot') {
      if (!picked(o, g).includes(xName)) { toast('Show that option first: press its picture.'); return; }
      const shot = await stagePicture(id);
      if (shot) await options(id, {do: 'shot', group: gName, option: xName, shot});
    } else if (what === 'shot-file') {
      const got = await browseFile('picture');
      if (got) await options(id, {do: 'shot', group: gName, option: xName, shot: (await api('/api/picture', got)).picture});
    } else if (what === 'rename') {
      const a = await askFor({title: 'The option', label: 'Name', value: xName, ok: 'Next'});
      if (a.did !== 'ok') return;
      const name = a.text || xName, n = await askFor({title: name, text: 'A short note about it, if you like.', label: 'Note', value: x.note || '', ok: 'Keep'});
      if (name !== xName) await options(id, {do: 'rename', group: gName, option: xName, name});
      if (n.did === 'ok' && n.text !== (x.note || '')) await options(id, {do: 'note', group: gName, option: name, note: n.text});
    } else if (what === 'rename_group') {
      const got = await askFor({title: 'Rename the group', label: 'Name', value: gName});
      if (got.did === 'ok' && got.text && got.text !== gName) await options(id, {do: 'rename_group', group: gName, name: got.text});
    } else if (what === 'remove_group') {
      if (!g.options.length || confirm(`Delete the group "${gName}" and its ${plural(g.options.length, 'option')}?`)) await options(id, {do: 'remove_group', group: gName});
    } else if (what === 'remove') {
      if (confirm(`Delete the option "${xName}"?`)) await options(id, {do: 'remove', group: gName, option: xName});
    }
  });

  box.addEventListener('cancel', e => { e.preventDefault(); close(); });
  box.addEventListener('click', e => {
    const b = e.target.closest('button');
    if (!b) return;
    const d = b.dataset;
    if (d.pk === 'close') close();
    else if (d.pk === 'add') add(b);
    else if (d.pk === 'save') save(b);
    else if (d.pk === 'all' || d.pk === 'none') { L.pick.forEach((p, i) => { p.on = d.pk === 'all' && !!L.mods[i].from; }); draw(); }
    else if (d.pk === 'cover-stage') coverStage();
    else if (d.pk === 'cover-file') coverFile();
    else if (d.pk === 'cover-none') { M.cover = ''; drawMake(); }
    else if (d.pkOwn) ownCopy(+d.pkOwn);
    else if (d.pkOpt) {
      const g = L.mods[+d.pkOpt].groups.find(x => x.name === d.gName), now = L.pick[+d.pkOpt].options;
      now[g.name] = g.type === 'one' ? [d.oName] : now[g.name].includes(d.oName) ? now[g.name].filter(n => n !== d.oName) : [...now[g.name], d.oName];
      draw();
    } else return;
    e.stopPropagation();
  });
  box.addEventListener('input', e => { if (e.target.dataset.mk) M[e.target.dataset.mk] = e.target.value; });
  box.addEventListener('change', e => {
    const t = e.target, d = t.dataset;
    if (t.id === 'pk-into') L.into = t.value;
    else if (d.pkMod) { L.pick[+d.pkMod].on = t.checked; draw(); }
    else if (d.pkSwap) { const off = L.pick[+d.pkSwap].off; if (t.checked) off.delete(+d.j); else off.add(+d.j); draw(); }
    else if (d.mkOn) { M.rows[+d.mkOn].on = t.checked; drawMake(); }
    else if (d.mkFiles) { const p = M.rows[+d.mkFiles].o.path; for (const r of M.rows) if (r.o.path === p) r.files = t.checked; drawMake(); }   // two mods of one outfit share its files
    else return;
    e.stopPropagation();
  });
  return {
    open, make, editor, groupTiles,
    click(d) {                                                                 // on the Mods page
      if (d.op) editOption(d.op, d.g, d.x);
      else if (d.pk === 'make-mod') make('mod', S.outfit);
      else if (d.pk === 'make') make('collection');
      else return false;
      return true;
    },
    change(t) {
      const d = t.dataset;
      if (d.opType) guard(options)(S.outfit, {do: 'type', group: d.opType, type: t.value});
      else if (d.opStart) guard(options)(S.outfit, {do: 'start', group: d.g, option: d.opStart, on: t.checked});
      else return false;
      return true;
    },
  };
}
