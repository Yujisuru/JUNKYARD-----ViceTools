// JUNKYARD and ViceTools - GPL-3.0-or-later. "What's new": the page that is there the moment the window opens, while the app loads behind it.
// A plain script at the top of the page, so that it is there at once. The app says WHATSNEW.ready() when it has loaded.
// Every drawing is made for these two apps (tools/make_art.py); nothing of the game is used.
(() => {
  const VERSION = '0.26.1', VT = document.body.classList.contains('vt'), NAME = VT ? 'ViceTools' : 'JUNKYARD', KEY = VT ? 'vt-' : 'jy-';
  const NEWS = VT ? [
    ['layers', 'Paint in layers', 'Colours, fabrics, trims and pictures lie on top of each other. Change any of them later.', 'workshop'],
    ['clipboard-check', 'Check my mod', 'Finds holes, tears and wrong bones before it goes to JUNKYARD, and fixes most.', 'workshop'],
    ['palette', 'Find its colours', 'Takes a print apart, so you can change one colour and keep the rest, folds and all.', 'workshop'],
    ['scissors', 'Hair, beards, makeup, tattoos', 'All in the library, with pictures, hash keys and 3D models.', 'library'],
    ['sparkles', 'A look of its own', 'A yellow room full of old television sets. Too loud? "Simple look", at the bottom left.', '']] : [
    ['sparkles', 'A look for each of them', 'Lucia in hot red, Jason in deep blue. Too loud? "Simple look", at the bottom left.', ''],
    ['scissors', 'Barber and tattoos', 'Every hairstyle, beard, makeup and tattoo, with pictures, hash keys and 3D models.', 'looks'],
    ['shirt', 'Real names on Cyberpunk mods', 'Drop in a whole Nexus download: its clothes come with their own names and icons.', 'mods'],
    ['camera', 'Everybody in 3D', 'Two batch files make every character and hairstyle, and they stand here and in ViceTools.', 'renders'],
    ['circle-check', 'Fixed in 0.26.1', 'Picking a character works again, and the window no longer freezes once its pictures are taken.', '']];
  const kept = (k, v) => { try { return v === undefined ? localStorage.getItem(KEY + k) : localStorage.setItem(KEY + k, v); } catch { return null; } };
  const calm = matchMedia('(prefers-reduced-motion: reduce)').matches, wait = ms => new Promise(ok => setTimeout(ok, ms));
  let again = false;   // F5 is no new start
  try { again = !!sessionStorage.getItem(KEY + 'news'); sessionStorage.setItem(KEY + 'news', '1'); } catch { /* shown each time then */ }
  const lit = () => document.body.classList.add('lit');

  // the heading: cut out of paper in JUNKYARD, sewn on in ViceTools
  const CUT = ['6% 4%, 97% 0, 92% 96%, 0 100%', '0 0, 94% 6%, 100% 100%, 7% 93%', '4% 8%, 100% 0, 96% 100%, 0 90%', '0 5%, 100% 3%, 93% 92%, 8% 100%'];
  const cutout = (text, from = 0) => [...text].map((c, i) => c === ' ' ? '<i class="in-gap"></i>' : `<i class="in-tile t${(i * 7 + from) % 5}" style="--n:${i};--r:${[-5, 4, -2, 7, -8, 3, -4, 6, -3][i % 9]}deg;clip-path:polygon(${CUT[(i * 3 + from) % 4]})">${c}</i>`).join('');
  const sewn = (text, from = 0) => [...text].map((c, i) => c === ' ' ? '<i class="in-gap"></i>' : `<i class="in-patch" style="--n:${i};--r:${[-6, 4, -3, 6, -5, 3, -4, 7, -3][i % 9]}deg;background-image:url(news/patch${(i * 2 + from) % 5 + 1}.svg)">${c}</i>`).join('');
  const tiles = VT ? sewn : cutout;
  const LINE = [['jeans', 9.2, 100], ['aloha', 12.6, 100], ['sock', 5.6, 88], ['dress', 9.6, 104], ['tee', 12.4, 98], ['shorts', 9.6, 96], ['tank', 10.6, 102], ['hoodie', 12.4, 100]];

  const el = document.createElement('div');
  el.id = 'whatsnew';
  el.setAttribute('role', 'dialog');
  el.setAttribute('aria-modal', 'true');
  el.setAttribute('aria-label', `What's new in ${NAME}`);
  const page = () => `<div class="in-sky">${VT ? '<div class="in-room"></div>' : '<div class="in-sun"></div><div class="in-dots"></div>'}</div>
      <div class="in-line"><svg class="in-rope" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><path d="M0 0Q50 200 100 0"/></svg>
      <div class="in-hang" aria-hidden="true">${LINE.map(([n, w, t], i) => { const u = (i + .5) / LINE.length * .9 + .05; return `<img alt="" src="news/c-${n}.svg" style="--u:${u.toFixed(3)};--v:${(4 * u * (1 - u)).toFixed(3)};--w:${w};--t:${(2.4 + (i * 7 % 5) * .32).toFixed(2)}s;--d:${(-i * .57).toFixed(2)}s">`; }).join('')}</div></div>
      <img class="in-palm" alt="" src="news/bigpalm.svg"><img class="in-palm in-other" alt="" src="news/bigpalm2.svg">
      <div class="in-panel"><header><h2 aria-label="What's new">${tiles('What\'s new', 2)}</h2><p>${NAME} ${VERSION}</p></header>
        <ul>${NEWS.map(([i, t, d, go], k) => `<li style="--n:${k}">${go ? `<button type="button" data-in-go="${go}">` : '<div>'}<svg class="i"><use href="#${i}"/></svg><span><b>${t}</b><small>${d}</small></span>${go ? '<em>Show me</em></button>' : '</div>'}</li>`).join('')}</ul>
        <footer><button type="button" class="in-start" data-in-go="">Start ${NAME}</button><label><input type="checkbox" id="in-every"${kept('news-every') === 'no' ? '' : ' checked'}> Show this at every start</label><button type="button" class="in-more" data-link="https://github.com/Yujisuru/JUNKYARD-----ViceTools/releases">Everything that changed</button></footer>
        <p class="in-by">JUNKYARD + ViceTools Features and Development by 3ˣ‿ˣSTYLE<br><button type="button" data-link="https://github.com/Boyley1996">Base UI inspiration by Boyley1996's LeonidaLabsSE (https://github.com/Boyley1996)</button></p></div>`;

  const hold = on => { for (const x of document.body.children) if (x !== el) x.inert = on; };
  let loaded = false, from = null, done;
  const ready = new Promise(ok => { done = () => { loaded = true; ok(); }; });
  function show(over) {
    kept('news-seen', VERSION);
    el.className = over ? 'in-late' : '';
    el.innerHTML = page();
    document.body.prepend(el);
    hold(true);
    el.querySelector('.in-start').focus({preventScroll: true});
  }
  let going = false;
  async function leave(go) {
    if (going) return;
    going = true;
    if (!loaded) {   // quicker than the app
      const b = el.querySelector('.in-start');
      b.textContent = 'Loading';
      b.setAttribute('aria-busy', 'true');
      await Promise.race([ready, wait(20000)]);
    }
    hold(false);
    if (go) dispatchEvent(new CustomEvent('news-go', {detail: go}));
    el.classList.add('in-leaving');   // the palms part, the washing goes up, and the window is there
    if (!calm) await wait(180);
    lit();
    if (!calm) await wait(520);
    el.remove();
    if (from && !go) from.focus?.({preventScroll: true});
    from = null;
    going = false;
  }
  el.addEventListener('click', e => {
    const b = e.target.closest('[data-in-go], [data-link]');
    if (b?.dataset.link) { e.stopPropagation(); fetch('/api/open', {method: 'POST', headers: {'X-JUNKYARD': '1'}, body: JSON.stringify({link: b.dataset.link})}).catch(() => {}); }
    else if (b) leave(b.dataset.inGo);
  });
  el.addEventListener('change', e => { if (e.target.id === 'in-every') kept('news-every', e.target.checked ? 'yes' : 'no'); });
  addEventListener('keydown', e => {   // the window's own keys wait
    if (!el.isConnected) return;
    if (e.key === 'Escape') { e.preventDefault(); leave(''); }
    e.stopPropagation();
  }, true);
  document.addEventListener('click', e => { const b = e.target.closest('[data-news]'); if (b) { from = b; window.WHATSNEW.open(); } });
  function letters(text, still) {   // a page's name in JUNKYARD; long ones go on in the next line, word by word
    let n = 0;
    const words = text.split(' ').map(w => { const at = n; n += w.length; return `<span style="--at:${at}">${cutout(w, text.length + at)}</span>`; });
    return `<span class="in-cut${still ? ' in-still' : ''}${text.length > 14 ? ' in-long' : ''}" aria-hidden="true">${words.join('')}</span>`;
  }
  window.WHATSNEW = {ready: done, open() { if (!el.isConnected) show(true); }, letters};
  if (again || new URLSearchParams(location.search).has('plain') || (kept('news-every') === 'no' && kept('news-seen') === VERSION)) lit();
  else {
    show(false);
    addEventListener('DOMContentLoaded', () => { if (el.isConnected && !going) hold(true); });   // the window behind it isn't there yet
  }
})();
