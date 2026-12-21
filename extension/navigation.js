/* Local DOM navigation only: no network requests, credentials or entitlement logic. */
(() => {
  'use strict';
  const selector = 'a[href],button,input:not([type="hidden"]),textarea,select,' +
    '[tabindex],[role="button"],[role="link"],[role="tab"],[role="option"],' +
    '.handleNext,.handlePrev';
  const arrows = new Set(['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight']);
  let selected = null;
  let keyboard = null;
  let playerControls = false;

  function editable(element) {
    return element instanceof HTMLElement && (element.isContentEditable ||
      element.matches('textarea,input:not([type="button"]):not([type="submit"]):not([type="checkbox"]):not([type="radio"]):not([type="range"])'));
  }

  function visible(element, onscreen = true) {
    if (!(element instanceof HTMLElement) || !element.isConnected ||
        element.matches(':disabled,[aria-disabled="true"]') || element.closest('[inert],[hidden]')) return false;
    const r = element.getBoundingClientRect();
    const style = getComputedStyle(element);
    if (r.width < 3 || r.height < 3 || style.visibility !== 'visible' || Number(style.opacity) === 0) return false;
    if (!onscreen) return true;
    if (r.bottom < 0 || r.top > innerHeight || r.right < 0 || r.left > innerWidth) return false;
    const x = Math.max(1, Math.min(innerWidth - 1, (r.left + r.right) / 2));
    const y = Math.max(1, Math.min(innerHeight - 1, (r.top + r.bottom) / 2));
    const top = document.elementFromPoint(x, y);
    return top && (element.contains(top) || top.contains(element));
  }

  function candidates() {
    const dialogs = [...document.querySelectorAll('[role="dialog"],dialog[open],[aria-modal="true"]')].filter(e => visible(e));
    const root = dialogs.at(-1) || document;
    return [...root.querySelectorAll(selector)].filter(element => {
      if (!visible(element)) return false;
      // Prefer the actual nested link/button, not its focusable wrapper.
      return ![...element.querySelectorAll(selector)].some(child => visible(child));
    });
  }

  function clear() {
    selected?.removeAttribute('data-family-cinema-focus');
    selected = null;
  }

  function choose(element) {
    clear();
    selected = element;
    element.setAttribute('data-family-cinema-focus', '');
    if (!element.matches(selector)) element.tabIndex = -1;
    element.focus({preventScroll: true});
    element.scrollIntoView({block: 'nearest', inline: 'nearest', behavior: 'instant'});
  }

  function next(items, current, key) {
    if (!current || !items.includes(current)) return items[0];
    const r = current.getBoundingClientRect();
    const horizontal = key === 'ArrowLeft' || key === 'ArrowRight';
    const sign = key === 'ArrowLeft' || key === 'ArrowUp' ? -1 : 1;
    const cx = (r.left + r.right) / 2, cy = (r.top + r.bottom) / 2;
    let best, score = Infinity;
    for (const element of items) {
      if (element === current) continue;
      const b = element.getBoundingClientRect();
      const dx = (b.left + b.right) / 2 - cx, dy = (b.top + b.bottom) / 2 - cy;
      const forward = sign * (horizontal ? dx : dy);
      if (forward < 3) continue;
      const overlap = horizontal ? b.bottom > r.top && b.top < r.bottom : b.right > r.left && b.left < r.right;
      const distance = forward + Math.abs(horizontal ? dy : dx) * 2 + (overlap ? 0 : 10000);
      if (distance < score) { best = element; score = distance; }
    }
    return best;
  }

  function move(key) {
    const items = candidates();
    const target = next(items, selected, key);
    if (target) { choose(target); return; }
    // Let long pages expose another row, including lazily rendered cards.
    const horizontal = key === 'ArrowLeft' || key === 'ArrowRight';
    const amount = (key === 'ArrowLeft' || key === 'ArrowUp' ? -1 : 1) * (horizontal ? innerWidth : innerHeight) * 0.6;
    let scroll = selected?.parentElement;
    while (scroll && scroll !== document.body) {
      const style = getComputedStyle(scroll);
      if (/(auto|scroll)/.test(horizontal ? style.overflowX : style.overflowY)) break;
      scroll = scroll.parentElement;
    }
    const scroller = !scroll || scroll === document.body || scroll === document.documentElement ? window : scroll;
    scroller.scrollBy({left: horizontal ? amount : 0, top: horizontal ? 0 : amount, behavior: 'instant'});
    requestAnimationFrame(() => { const target = next(candidates(), selected, key); if (target) choose(target); });
  }

  function videoMode() {
    return [...document.querySelectorAll('video')].some(video => {
      const r = video.getBoundingClientRect();
      return visible(video) && r.width >= innerWidth * 0.5 && r.height >= innerHeight * 0.45 &&
        (document.fullscreenElement || /\/watch(?:\/|$)/.test(location.pathname) ||
         location.pathname.includes('/gp/video/') || video.closest('[data-testid*="player"],.webPlayerUIContainer'));
    });
  }

  function searchField(element) {
    return element instanceof HTMLInputElement && !element.readOnly &&
      (element.type === 'search' || (element.type === 'text' &&
       /search|cerca|ricerca/i.test([element.name, element.id, element.placeholder, element.getAttribute('aria-label')].join(' '))));
  }

  function openKeyboard(input) {
    if (keyboard) return;
    const host = document.createElement('div');
    host.setAttribute('data-family-cinema-keyboard', '');
    // Closed shadow DOM keeps provider styles and handlers out of the keyboard.
    const root = host.attachShadow({mode: 'closed'});
    const style = document.createElement('style');
    style.textContent = `:host{all:initial;position:fixed;inset:auto 2vw 2vh;z-index:2147483647}
      section{background:#101827;color:white;border:3px solid #65e9ff;border-radius:20px;padding:20px;font:24px system-ui;box-shadow:0 0 60px #000}
      output{display:block;min-height:1.5em;margin-bottom:12px;overflow-wrap:anywhere}
      .keys{display:grid;grid-template-columns:repeat(10,1fr);gap:8px}
      button{font:24px system-ui;color:white;background:#24344a;border:0;border-radius:8px;min-height:48px}
      button.active{background:#65e9ff;color:#071525;outline:3px solid white}
      p{font-size:18px;margin:12px 0 0}`;
    root.append(style);
    const section = document.createElement('section');
    section.setAttribute('role', 'dialog'); section.setAttribute('aria-label', 'Search keyboard');
    const output = document.createElement('output'); output.textContent = input.value;
    const grid = document.createElement('div'); grid.className = 'keys';
    section.append(output, grid);
    const hint = document.createElement('p'); hint.textContent = 'Arrows + OK · Back closes · Physical keyboard also works';
    section.append(hint); root.append(section); document.documentElement.append(host);
    const labels = [...'abcdefghijklmnopqrstuvwxyz0123456789', 'Space', 'Delete', 'Search', 'Close'];
    const buttons = labels.map(label => {
      const button = document.createElement('button'); button.textContent = label;
      button.type = 'button'; button.addEventListener('click', () => activate(label)); grid.append(button); return button;
    });
    let index = 0;
    const highlight = () => buttons.forEach((b, i) => { b.classList.toggle('active', i === index); });
    function update(value) {
      // Native setter + input event also notify controlled React search inputs.
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, value);
      input.dispatchEvent(new Event('input', {bubbles: true}));
      output.textContent = input.value;
    }
    function close() {
      host.remove(); keyboard = null;
      if (input.isConnected) choose(input);
    }
    function activate(label) {
      if (!input.isConnected) { close(); return; }
      if (label === 'Close') { close(); return; }
      if (label === 'Search') {
        close(); input.dispatchEvent(new Event('change', {bubbles: true}));
        input.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', code: 'Enter', bubbles: true}));
        input.dispatchEvent(new KeyboardEvent('keyup', {key: 'Enter', code: 'Enter', bubbles: true}));
        // Most providers either live-search or submit the input's form.
        if (input.form) input.form.requestSubmit();
        input.blur(); clear(); return;
      }
      update(label === 'Delete' ? [...input.value].slice(0, -1).join('') : input.value + (label === 'Space' ? ' ' : label));
    }
    keyboard = {
      close,
      key(key) {
        if (key === 'ArrowRight') index = Math.min(buttons.length - 1, index + 1);
        else if (key === 'ArrowLeft') index = Math.max(0, index - 1);
        else if (key === 'ArrowDown') index = Math.min(buttons.length - 1, index + 10);
        else if (key === 'ArrowUp') index = Math.max(0, index - 10);
        else if (key === 'Enter' || key === 'NumpadEnter') activate(labels[index]);
        else if (key === 'Escape' || key === 'BrowserBack') close();
        else if (key === 'Backspace') activate('Delete');
        else if (key.length === 1) update(input.value + key);
        else return false;
        highlight(); return true;
      }
    };
    input.blur(); highlight();
  }

  function back() {
    const dialog = [...document.querySelectorAll('[role="dialog"],dialog[open],[aria-modal="true"]')].filter(e => visible(e)).at(-1);
    if (dialog) {
      const close = [...dialog.querySelectorAll('button,[role="button"],a')].find(e =>
        visible(e) && /close|dismiss|chiudi/i.test([e.getAttribute('aria-label'), e.title, e.textContent].join(' ')));
      if (close) { close.click(); clear(); return true; }
      if (dialog instanceof HTMLDialogElement) { dialog.close(); clear(); return true; }
      return false; // Preserve the site's Escape handler when a close button is unknown.
    }
    if (history.length > 1) { history.back(); clear(); return true; }
    return false;
  }

  window.addEventListener('keydown', event => {
    // Remapad/provider-generated key events keep their own meaning.
    if (!event.isTrusted || event.ctrlKey || event.metaKey || event.altKey || event.isComposing) return;
    // Leave window-filling YouTube controls to the fullscreen adapter, regardless of load order.
    if (!editable(document.activeElement) && document.documentElement.hasAttribute('data-family-cinema-youtube-fullscreen') &&
        ['Escape', 'BrowserBack', 'Backspace', 'f', 'F'].includes(event.key)) return;
    let handled = false;
    if (keyboard) handled = keyboard.key(event.key);
    else {
      const active = document.activeElement;
      const inVideo = videoMode();
      if (!inVideo) playerControls = false;
      if (event.key === 'Tab' && inVideo) { playerControls = true; return; }
      if (event.key === 'BrowserBack' || (['Escape', 'Backspace'].includes(event.key) && !editable(active))) {
        handled = back();
      } else if (editable(active) && active !== selected) {
        return; // Normal mouse/keyboard editing, including password and login inputs.
      } else if (inVideo && !playerControls) {
        clear();
        if (event.key === 'Enter') {
          const video = [...document.querySelectorAll('video')].find(v => visible(v));
          if (video) { if (video.paused) video.play().catch(() => {}); else video.pause(); handled = true; }
        }
      } else if (arrows.has(event.key)) {
        move(event.key); handled = true;
      } else if (event.key === 'Enter') {
        if (!selected || !visible(selected)) { const first = candidates()[0]; if (first) choose(first); }
        else if (searchField(selected)) openKeyboard(selected);
        else if (editable(selected)) { const input = selected; clear(); input.focus(); }
        else selected.click();
        handled = true;
      }
    }
    if (handled) { event.preventDefault(); event.stopImmediatePropagation(); }
  }, true);

  window.addEventListener('pointerdown', event => {
    if (!event.composedPath().some(e => e instanceof HTMLElement && e.hasAttribute('data-family-cinema-keyboard'))) {
      keyboard?.close(); clear(); playerControls = false;
    }
  }, true);
})();
