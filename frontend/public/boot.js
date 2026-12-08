/*
 * Runs before the first paint (the CSP allows only same-origin scripts, so this is a file, not inline):
 * - sets <html> classes from the saved appearance (src/lib/appearance.ts): dark, solid, still;
 * - preloads this page's background photo, and on the home page the hero sky (route map and sizes come
 *   from the #tp-boot JSON that vite.config.ts writes into index.html, the same srcset the page's <img> uses).
 */
(function () {
  var root = document.documentElement;
  function mq(q) {
    try {
      return window.matchMedia(q).matches;
    } catch (e) {
      return false;
    }
  }
  var a = {};
  try {
    a = JSON.parse(window.localStorage.getItem('tp-appearance') || '{}') || {};
  } catch (e) {
    a = {};
  }
  if (a.theme === 'dark' || (a.theme !== 'light' && mq('(prefers-color-scheme: dark)'))) root.classList.add('dark');
  if (a.reduceTransparency === true || mq('(prefers-reduced-transparency: reduce)')) root.classList.add('solid');
  if (a.reduceMotion === true || mq('(prefers-reduced-motion: reduce)')) root.classList.add('still');

  var data;
  try {
    data = JSON.parse(document.getElementById('tp-boot').textContent);
  } catch (e) {
    return;
  }
  var path = window.location.pathname;
  var name = data.default;
  for (var i = 0; i < data.routes.length; i++) {
    var p = data.routes[i][0];
    if (p.charAt(p.length - 1) === '*' ? path.indexOf(p.slice(0, -1)) === 0 : path === p) {
      name = data.routes[i][1];
      break;
    }
  }
  function preload(key) {
    var tall = data.images[key + '-mobile'];
    var entry = tall && mq(data.portrait) ? tall : data.images[key];
    if (!entry) return;
    var link = document.createElement('link');
    link.rel = 'preload';
    link.as = 'image';
    link.href = entry.src;
    if (entry.srcset) {
      link.setAttribute('imagesrcset', entry.srcset);
      link.setAttribute('imagesizes', '100vw');
    }
    link.setAttribute('fetchpriority', 'high');
    document.head.appendChild(link);
  }
  // The home page opens with its hero: its sky is the first thing seen (Prompt 13).
  if (path === '/') preload('hero-sky');
  preload(name);
})();
