// JUNKYARD and ViceTools - GPL-3.0-or-later. What the game has for a head and a skin: hairstyles, their colours, beards, brows, lashes, makeup and tattoos,
// as lists for both windows, and the pictures of them that the window takes by itself. Names and hash keys are Save Garage's tables (NotHGM);
// everything else is read from the player's own game.
export const LISTS = [['hair', 'Hairstyles', 'scissors'], ['colours', 'Hair colours', 'palette'], ['beards', 'Beards', 'user'], ['brows', 'Brows and lashes', 'eye'], ['makeup', 'Makeup', 'drama'], ['tattoos', 'Tattoos', 'pen-tool']];
export const FACES = ['hair', 'beards', 'brows', 'lashes', 'makeup'], WORN = [...FACES, 'tattoos'];   // the kinds SixNG can put on a lead
const ICON = {hair: 'scissors', beards: 'user', brows: 'eye', lashes: 'eye', makeup: 'drama', tattoos: 'pen-tool'};
const KEPT = {barber: 'At the barber', sold: 'At the barber', story: 'From the story', npc: 'Worn by NPCs', game: 'In the files'};
const ZONE = {Head: 'Head and neck', Upper: 'Upper body and arms', Lower: 'Legs'};

// d: library.json, st: the answer of /api/lib, pic(kind, id): the address of a picture
// -> [{id, h: hash key, n: name, w: whom it fits ('L', 'J', 'LJ' or ''), kind, chip: its group, pics: [address or ''], ...}]
export const lookList = (cat, of) => rows(cat, of).sort((a, b) => !!b.pics[0] - !!a.pics[0]);   // those with a picture first
function rows(cat, {d, st, pic}) {
  const shots = new Set(st.shots), scan = st.scan || {};
  if (cat === 'tattoos') {
    const seen = new Map((scan.tattoos || []).map(t => [t.h, t]));
    return d.tattoos.map(t => { const x = seen.get(t.h); seen.delete(t.h); return {...t, x, chip: x?.z ? ZONE[x.z] || x.z : t.z || 'Place not known', style: d.styles[t.y]}; })
      .concat([...seen.values()].map(x => ({h: x.h, n: x.n || 'Tattoo ' + x.h, w: x.w, x, chip: ZONE[x.z] || 'Place not known'})))
      .map(t => ({...t, g: null, id: t.h, kind: 'tattoos', pics: [shots.has('tattoos-' + t.h) ? pic('tattoos', t.h) : '']}));
  }
  const own = {hair: d.hair, colours: [...d.colours, ...d.beard_colours.map(c => ({...c, beard: true}))], beards: d.beards, brows: [...d.brows.map(r => ({...r, t: 'Brows'})), ...d.lashes.map(r => ({...r, t: 'Lashes'}))], makeup: []}[cat];
  const more = cat === 'brows' ? [...(scan.brows || []).map(r => ({...r, t: 'Brows'})), ...(scan.lashes || []).map(r => ({...r, t: 'Lashes'}))] : scan[cat] || [], by = new Map(own.map(r => [r.h, {...r}]));
  for (const x of more) by.set(x.h, {k: 'sold', ...x, ...(by.get(x.h) || {}), m: x.m || by.get(x.h)?.m, p: x.p});
  if (cat === 'hair') for (const [h, r] of Object.entries(st.hair)) by.set(h, {h, n: r.n, w: '', k: 'npc', ...(by.get(h) || {}), m: r.m || by.get(h)?.m, r});
  return [...by.values()].map(r => {
    const kind = cat === 'brows' ? r.t.toLowerCase() : cat;
    return {...r, id: r.h, kind, chip: r.t || (r.beard ? 'For beards' : KEPT[r.k] || typeof r.c === 'string' && r.c || ''), pics: [cat === 'hair' && r.r || shots.has(`${kind}-${r.h}`) ? pic(kind, r.h) : ''], sw: cat === 'colours' ? r.c : null};
  });
}
export const wordsOf = x => ` ${x.n} ${x.h} ${x.m || ''} ${x.o || ''} ${x.r?.who || ''} ${x.x?.t || ''} ${x.style || ''}`.toLowerCase();
export const blankOf = (x, icon) => x.sw ? `<i class="dab" style="--a:${x.sw[0] || '#6b687b'};--b:${x.sw[1] || x.sw[0] || '#6b687b'}"></i>` : icon(ICON[x.kind], 'faint');
export const camOf = x => FACES.includes(x.kind) ? 'face' : x.kind === 'tattoos' ? {Legs: 'legs', 'Head and neck': 'face', 'Left leg': 'legs', 'Right leg': 'legs'}[x.chip] || 'top' : 'full';
export const shotOf = x => ['makeup', 'brows', 'lashes'].includes(x.kind) ? 'close' : camOf(x);

// ---- the pictures of a whole list: each one put on Lucia or Jason, photographed beside the stage, and kept. It goes on where it was.
// view(): the 3D view, changed(x): one more has its picture (or the run ended, without x)
export function createTaker({api, view, changed}) {
  let run = null;
  const rest = ms => new Promise(ok => setTimeout(ok, ms)), T = {
    get run() { return run; },
    left: (list, st) => { const none = new Set(st.none); return list.filter(x => WORN.includes(x.kind) && !x.pics[0] && !none.has(`${x.kind}-${x.h}`)); },
    async portrait(x, r) {                                                      // of an item on a person that SixNG has made. -> the picture, kept
      const [one, hair] = await Promise.all([api('/api/person.glb?key=' + r.key), r.hair ? api('/api/person.glb?hair=1&key=' + r.key) : null]);
      await api('/api/lib/keep', {kind: x.kind, id: x.h, picture: await view().bust(one, hair, shotOf(x))});
    },
    words() {
      const p = run.times.length ? run.times.reduce((a, b) => a + b, 0) / run.times.length * (run.total - run.n) / 60000 : 0;
      return `Taking the pictures of ${run.label.toLowerCase()}: ${run.n.toLocaleString()} of ${run.total.toLocaleString()}${p >= 90 ? `, about ${Math.round(p / 60)} hours left` : p > 1 ? `, about ${Math.round(p)} minutes left` : ''}${run.waits ? '. It waits for what you picked' : ''}`;
    },
    stop() { if (run) run.stop = true; },
    async start(label, list) {
      if (run || !view()) return;
      run = {label, total: list.length, n: 0, made: 0, none: 0, stop: false, waits: false, times: [], error: ''};
      let bad = 0;
      changed(null);
      for (const x of list) {
        const t = performance.now();
        try {
          let r = null;
          while (!run.stop) {
            r = await api('/api/lib/on', {kind: x.kind, code: x.h, who: x.w === 'J' ? 'jason' : 'lucia', aside: true});
            run.waits = !!r.busy;
            if (!r.busy) break;
            changed(null);
            await rest(2500);
          }
          if (run.stop && !r?.key) break;
          if (r.key) { await T.portrait(x, r); run.made++; run.times = [...run.times, performance.now() - t].slice(-12); }
          run.n++;
          if (r.none) run.none++;
          bad = 0;
          changed(r.none ? null : x);
        } catch (e) {
          run.n++;
          if (++bad >= 4) { run.error = e.message; break; }                     // one that can't be made is passed over; four in a row are something else
          await rest(1500);
        }
        if (run.stop) break;
      }
      const end = run;
      run = null;
      changed(null, end);
    }};
  return T;
}
export async function followReading(api, tick) {                               // while SixNG lists what the game has. -> the last answer of /api/lib
  for (;;) {
    const st = await api('/api/lib');
    if (!st.job || st.job.done) return st;
    tick(st);
    await new Promise(ok => setTimeout(ok, 700));
  }
}
