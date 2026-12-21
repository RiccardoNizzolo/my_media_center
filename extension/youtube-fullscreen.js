/* Fill the kiosk window without requiring a browser fullscreen permission gesture. */
(() => {
  'use strict';
  if (location.hostname !== 'www.youtube.com') return;
  const attribute = 'data-family-cinema-youtube-fullscreen';
  const playerAttribute = 'data-family-cinema-fullscreen-player';
  const ancestorAttribute = 'data-family-cinema-fullscreen-ancestor';
  let currentId = null;
  let dismissed = false;
  let player = null;
  let ancestors = [];
  let queued = false;
  let nativeFullscreen = false;

  function clear() {
    document.documentElement.removeAttribute(attribute);
    player?.removeAttribute(playerAttribute);
    for (const element of ancestors) element.removeAttribute(ancestorAttribute);
    ancestors = [];
    player = null;
  }

  function update() {
    queued = false;
    const id = location.pathname === '/watch' ? new URL(location.href).searchParams.get('v') : null;
    if (id !== currentId) { currentId = id; dismissed = false; clear(); }
    const candidate = currentId && !dismissed ? document.querySelector('#movie_player') : null;
    if (!candidate?.querySelector('video')) { clear(); return; }
    if (candidate === player) return;
    clear();
    player = candidate;
    player.setAttribute(playerAttribute, '');
    for (let element = player.parentElement; element && element !== document.documentElement; element = element.parentElement) {
      element.setAttribute(ancestorAttribute, '');
      ancestors.push(element);
    }
    document.documentElement.setAttribute(attribute, '');
  }

  function schedule() {
    if (!queued) { queued = true; requestAnimationFrame(update); }
  }

  function editing(element) {
    return element instanceof HTMLElement && (element.isContentEditable || element.matches('input,textarea,select'));
  }

  window.addEventListener('keydown', event => {
    if (!event.isTrusted || event.ctrlKey || event.altKey || event.metaKey || event.isComposing || editing(event.target)) return;
    const active = document.documentElement.hasAttribute(attribute);
    const toggle = event.key.toLowerCase() === 'f';
    const exit = ['Escape', 'BrowserBack', 'Backspace'].includes(event.key);
    if (!currentId || (!toggle && !(active && exit)) || document.fullscreenElement) return;
    dismissed = active;
    update();
    event.preventDefault();
    event.stopImmediatePropagation();
  }, true);

  // In window-filling mode, the player's fullscreen button acts as its exit button.
  window.addEventListener('click', event => {
    if (!event.isTrusted || !document.documentElement.hasAttribute(attribute) || document.fullscreenElement) return;
    if (event.target instanceof Element && event.target.closest('.ytp-fullscreen-button')) {
      dismissed = true;
      update();
      event.preventDefault();
      event.stopImmediatePropagation();
    }
  }, true);

  document.addEventListener('fullscreenchange', () => {
    if (document.fullscreenElement) nativeFullscreen = true;
    else if (nativeFullscreen) { nativeFullscreen = false; dismissed = true; update(); }
  });

  new MutationObserver(schedule).observe(document.documentElement, {childList: true, subtree: true});
  for (const name of ['yt-navigate-finish', 'yt-page-data-updated', 'popstate']) window.addEventListener(name, schedule);
  update();
})();
