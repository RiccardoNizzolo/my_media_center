/* Real Chromium layout/key events against provider-shaped fixtures, not live accounts. */
const {test, before, after, beforeEach, afterEach} = require('node:test');
const assert = require('node:assert/strict');
const {chromium} = require('playwright');
const path = require('node:path');
let browser, page;
before(async () => { browser = await chromium.launch({headless: true, executablePath: process.env.FAMILY_CINEMA_TEST_BROWSER}); });
after(async () => { await browser?.close(); });
beforeEach(async () => {
  page = await browser.newPage({viewport: {width: 1280, height: 800}});
  await page.route('https://www.netflix.com/**', route => route.fulfill({contentType: 'text/html', body: '<html></html>'}));
  await page.goto('https://www.netflix.com/browse');
});
afterEach(async () => { await page?.close(); });
async function fixture(html) {
  await page.setContent(`<style>body{margin:40px}button,a,input{display:inline-block;width:180px;height:80px;margin:10px} .row{display:flex}</style>${html}`);
  await page.addStyleTag({path: path.resolve('extension/navigation.css')});
  await page.addScriptTag({path: path.resolve('extension/navigation.js')});
}
async function chosen() { return page.locator('[data-family-cinema-focus]').getAttribute('id'); }

test('arrows select cards by row and column; OK activates exactly once', async () => {
  await fixture('<div class="row"><button id="a">A</button><button id="b">B</button></div><div class="row"><button id="c">C</button><button id="d">D</button></div>');
  await page.evaluate(() => { window.clicked = 0; document.querySelector('#d').onclick = () => window.clicked++; });
  await page.keyboard.press('ArrowRight'); assert.equal(await chosen(), 'a');
  await page.keyboard.press('ArrowRight'); assert.equal(await chosen(), 'b');
  await page.keyboard.press('ArrowDown'); assert.equal(await chosen(), 'd');
  await page.keyboard.press('Enter'); assert.equal(await page.evaluate(() => window.clicked), 1);
  await page.keyboard.press('ArrowLeft'); assert.equal(await chosen(), 'c');
  await page.keyboard.press('ArrowUp'); assert.equal(await chosen(), 'a');
});

test('hidden and disabled controls are skipped; visible modal traps navigation and Back closes it', async () => {
  await fixture('<button id="background">Background</button><dialog open style="position:fixed;inset:30px;background:white"><button hidden>Hidden</button><button disabled>Disabled</button><button id="first">Movie</button><button id="close" aria-label="Close">X</button></dialog>');
  await page.evaluate(() => { document.querySelector('#close').onclick = () => document.querySelector('dialog').close(); });
  await page.keyboard.press('ArrowRight'); assert.equal(await chosen(), 'first');
  await page.keyboard.press('Escape'); assert.equal(await page.locator('dialog').isVisible(), false);
});

test('search keyboard edits the provider input, emits input events, and submits its form', async () => {
  await fixture('<form><input id="search" type="search" name="q"></form>');
  await page.evaluate(() => {
    window.inputs = 0; window.submits = 0;
    document.querySelector('input').addEventListener('input', () => window.inputs++);
    document.querySelector('form').onsubmit = event => { event.preventDefault(); window.submits++; };
  });
  await page.keyboard.press('ArrowRight'); await page.keyboard.press('Enter');
  assert.equal(await page.locator('[data-family-cinema-keyboard]').count(), 1);
  await page.keyboard.press('Enter'); // a
  await page.keyboard.press('ArrowRight'); await page.keyboard.press('Enter'); // b
  assert.equal(await page.locator('input').inputValue(), 'ab');
  await page.keyboard.press('Backspace'); assert.equal(await page.locator('input').inputValue(), 'a');
  await page.keyboard.type('cat');
  assert.equal(await page.locator('input').inputValue(), 'acat');
  assert.equal(await page.evaluate(() => window.inputs), 6);
  // From b (1) -> 11 -> 21 -> 31 -> 38 (Search).
  for (let i = 0; i < 3; i++) await page.keyboard.press('ArrowDown');
  for (let i = 0; i < 7; i++) await page.keyboard.press('ArrowRight');
  await page.keyboard.press('Enter');
  assert.equal(await page.locator('[data-family-cinema-keyboard]').count(), 0);
  assert.equal(await page.evaluate(() => window.submits), 1);
});

test('mouse typing and passwords keep native editing; Back closes the on-screen keyboard', async () => {
  await fixture('<input id="password" type="password"><input id="search" type="search">');
  await page.locator('#password').click(); await page.keyboard.type('example');
  await page.keyboard.press('ArrowLeft'); await page.keyboard.type('X');
  assert.equal(await page.locator('#password').inputValue(), 'examplXe');
  await page.locator('#password').blur();
  await page.keyboard.press('ArrowRight'); await page.keyboard.press('ArrowRight');
  await page.keyboard.press('Enter');
  await page.keyboard.press('Escape');
  assert.equal(await page.locator('[data-family-cinema-keyboard]').count(), 0);
  await page.locator('#search').click(); await page.keyboard.type('cat');
  assert.equal(await page.locator('#search').inputValue(), 'cat');
  assert.equal(await page.locator('[data-family-cinema-focus]').count(), 0);
});

test('new SPA cards and removed selections are discovered without reload', async () => {
  await fixture('<div class="row"><button id="a">A</button><button id="b">B</button></div>');
  await page.keyboard.press('ArrowRight');
  await page.evaluate(() => { document.querySelector('#a').remove(); document.querySelector('.row').insertAdjacentHTML('beforeend', '<button id="c">C</button>'); });
  await page.keyboard.press('ArrowRight'); assert.equal(await chosen(), 'b');
  await page.keyboard.press('ArrowRight'); assert.equal(await chosen(), 'c');
});

test('arrows scroll a long page to reveal further rows', async () => {
  await fixture(Array.from({length: 12}, (_, i) => `<div style="height:180px"><button id="row${i}">Movie ${i}</button></div>`).join(''));
  await page.keyboard.press('ArrowDown');
  for (let i = 0; i < 9; i++) {
    await page.keyboard.press('ArrowDown');
    await page.evaluate(() => new Promise(requestAnimationFrame));
  }
  assert.ok(await page.evaluate(() => scrollY) > 0);
  assert.ok(Number((await chosen()).replace('row', '')) >= 7);
});

test('Back returns through browser history; synthetic gamepad key events are left alone', async () => {
  await fixture('<button id="a">A</button>');
  await page.evaluate(() => {
    history.pushState({}, '', '/browse/genre/1');
    window.syntheticCancelled = !window.dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowRight', cancelable: true}));
  });
  assert.equal(await page.evaluate(() => window.syntheticCancelled), false);
  assert.equal(await page.locator('[data-family-cinema-focus]').count(), 0);
  await page.keyboard.press('Escape');
  await page.waitForURL('https://www.netflix.com/browse');
});

test('video arrows reach the player, and OK toggles playback without opening a background link', async () => {
  await page.goto('https://www.netflix.com/watch/12345678');
  await fixture('<video style="width:1100px;height:620px"></video><button id="a">Recommendation</button>');
  await page.evaluate(() => {
    window.arrows = 0; window.plays = 0;
    document.querySelector('video').play = () => { window.plays++; return Promise.resolve(); };
    window.addEventListener('keydown', event => { if (event.key === 'ArrowRight') window.arrows++; });
  });
  await page.keyboard.press('ArrowRight'); assert.equal(await page.evaluate(() => window.arrows), 1);
  await page.keyboard.press('Enter'); assert.equal(await page.evaluate(() => window.plays), 1);
  assert.equal(await page.locator('[data-family-cinema-focus]').count(), 0);
});

test('F7 opens parent approval only from a real keypress', async () => {
  await page.evaluate(() => {
    window.messages = [];
    window.chrome = {runtime:{sendMessage(message, callback) { window.messages.push(message); callback({ok:true}); }}};
  });
  await page.addScriptTag({path:path.resolve('extension/approve.js')});
  await page.evaluate(() => dispatchEvent(new KeyboardEvent('keydown', {key:'F7'})));
  assert.equal(await page.evaluate(() => window.messages.length), 0);
  await page.keyboard.press('F7');
  assert.equal(await page.evaluate(() => window.messages[0].op), 'configure-title');
});

test('configuration pre-fills Netflix series and requires explicit save; catalog names render as text', async () => {
  const fs = require('node:fs');
  await page.goto('https://www.netflix.com/browse?url=' + encodeURIComponent('https://www.netflix.com/it/title/70278879') + '&name=Daniel');
  await page.setContent(fs.readFileSync('extension/configuration.html', 'utf8'));
  await page.evaluate(() => {
    window.messages = [];
    window.chrome = {runtime:{sendNativeMessage(host, message, callback) {
      window.messages.push(message);
      callback({ok:true, titles:[{id:1, provider:'netflix', name:'<img src=x onerror=alert(1)>', url:'https://www.netflix.com/watch/12345678'}]});
    }}};
  });
  await page.addScriptTag({path:path.resolve('extension/configuration.js')});
  assert.equal(await page.locator('#url').inputValue(), 'https://www.netflix.com/browse?jbv=70278879');
  assert.equal(await page.locator('#titles img').count(), 0);
  assert.deepEqual(await page.evaluate(() => window.messages.map(m => m.op)), ['catalog-list']);
  await page.getByRole('button', {name:'Add to whitelist', exact:true}).click();
  assert.equal(await page.evaluate(() => window.messages[1].op), 'catalog-add');
  assert.equal(await page.locator('#status').textContent(), 'Added to whitelist. F10 returns to the launcher.');
});

test('background shortcut checks parent authorization and never forwards content mutations', async () => {
  await page.evaluate(() => {
    window.nativeCalls = []; window.opened = []; window.authorized = false;
    window.chrome = {
      runtime: {
        onMessage:{addListener(listener) { window.handler = listener; }},
        sendNativeMessage(host, message, callback) {
          window.nativeCalls.push(message);
          callback({ok:window.authorized, message:'Enter Parent mode with your PIN first.'});
        },
        getURL:path => 'chrome-extension://' + 'a'.repeat(32) + '/' + path
      },
      tabs:{update(id, properties) { window.opened.push(properties.url); }}
    };
  });
  await page.addScriptTag({path:path.resolve('extension/background.js')});
  await page.evaluate(() => {
    const sender = {frameId:0, tab:{id:1}, url:'https://www.netflix.com/browse?jbv=70278879'};
    window.handler({op:'catalog-remove', id:1}, sender, () => {});
    window.handler({op:'configure-title'}, sender, result => { window.denied = result; });
  });
  assert.equal(await page.evaluate(() => window.nativeCalls.length), 1);
  assert.equal(await page.evaluate(() => window.opened.length), 0);
  assert.equal(await page.evaluate(() => window.denied.ok), false);
  await page.evaluate(() => {
    window.authorized = true;
    window.handler({op:'configure-title', name:'Daniel'}, {frameId:0, tab:{id:1}, url:'https://www.netflix.com/browse?jbv=70278879'}, () => {});
  });
  assert.match(await page.evaluate(() => window.opened[0]), /configuration.html\?url=/);
});

test('parent configuration preserves text deletion and uses remote Del to go back', async () => {
  const fs = require('node:fs');
  await page.setContent(fs.readFileSync('extension/configuration.html', 'utf8'));
  await page.evaluate(() => {
    window.backs = 0;
    history.back = () => { window.backs++; };
    window.chrome = {runtime:{sendNativeMessage(host, message, callback) { callback({ok:true, titles:[]}); }}};
  });
  await page.addScriptTag({path:path.resolve('extension/configuration.js')});
  await page.locator('#name').fill('Movie');
  await page.keyboard.press('Backspace');
  assert.equal(await page.locator('#name').inputValue(), 'Movi');
  assert.equal(await page.evaluate(() => window.backs), 0);
  await page.locator('#back').focus();
  await page.keyboard.press('Backspace');
  assert.equal(await page.evaluate(() => window.backs), 1);
});
