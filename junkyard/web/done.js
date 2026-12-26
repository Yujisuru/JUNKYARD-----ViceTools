// JUNKYARD and ViceTools - GPL-3.0-or-later. Saying that something is done: a line at the top, with the way back in it, and the big word across
// the window when the player has confirmed something large. After Save Garage's "Edits saved" (NotHGM).
const esc = t => String(t ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const icon = n => `<svg class="i" aria-hidden="true"><use href="#${n}"/></svg>`;

export function say(text, kind = '', action = null) {                            // action: ['Undo', what it does]
  const box = document.querySelector('#toasts'), el = document.createElement('div');
  el.className = `toast ${kind}`;
  el.innerHTML = icon(kind === 'bad' ? 'triangle-alert' : kind === 'good' ? 'circle-check' : 'info') + `<span>${esc(text)}</span>` + (action ? `<button type="button">${esc(action[0])}</button>` : '');
  if (action) el.querySelector('button').addEventListener('click', e => { e.stopPropagation(); el.remove(); action[1](); });
  box.append(el);
  try { if (box.matches(':popover-open')) box.hidePopover(); box.showPopover(); } catch { /* shown in the page */ }   // above any open dialog
  while (box.children.length > 3) box.firstChild.remove();
  setTimeout(() => el.remove(), kind === 'bad' ? 9000 : action ? 7000 : 4200);
}

export function moment(big, small = '', stay = 2400) {                            // resolves when it is gone: by itself, by a click or by a key
  const el = document.querySelector('#passed');
  el.innerHTML = `<div class="band"><p class="big">${esc(big)}</p><span class="line"></span><p class="small">${esc(small)}</p></div>`;
  el.classList.remove('gone');
  el.hidden = false;
  return new Promise(ok => {
    let over = false;
    const end = () => {
      if (over) return;
      over = true;
      clearTimeout(late);
      removeEventListener('keydown', key, true);
      el.classList.add('gone');
      setTimeout(() => { el.hidden = true; ok(); }, matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : 340);
    };
    const key = e => { if (e.key === 'Escape' || e.key === 'Enter' || e.key === ' ') { e.preventDefault(); e.stopPropagation(); end(); } }, late = setTimeout(end, stay);
    el.onclick = end;
    addEventListener('keydown', key, true);
  });
}
