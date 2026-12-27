// JUNKYARD and ViceTools - GPL-3.0-or-later. The two looks: the loud one of each window (punch.css, tv.css) and the simple one that both share (simple.css).
// A plain script in the head, so that the page is drawn in the right one from the start. A cookie of 127.0.0.1 is the same for every port: that way
// what is chosen in one window goes for the other as well.
(() => {
  const loud = document.getElementById('loud'), simple = document.getElementById('simple'), page = document.documentElement;
  const wanted = () => /(?:^|;\s*)junkyard-look=simple(?:;|$)/.test(document.cookie);
  function apply() {
    const on = wanted(), [to, from] = on ? [simple, loud] : [loud, simple];
    if (page.classList.contains('simple') === on && from.disabled) return;
    const off = () => { from.disabled = true; page.classList.toggle('simple', on); dispatchEvent(new Event('look-changed')); };
    to.disabled = false;
    if (to.sheet || document.readyState === 'loading') off(); else to.addEventListener('load', off, {once: true});   // never a moment without either
  }
  apply();
  addEventListener('focus', apply);
  addEventListener('click', e => {
    if (!e.target.closest?.('[data-look-switch]')) return;
    document.cookie = `junkyard-look=${wanted() ? 'loud' : 'simple'}; path=/; max-age=${400 * 86400}; samesite=strict`;
    apply();
  });
})();
