const {test, before, after, beforeEach, afterEach} = require('node:test');
const assert = require('node:assert/strict');
const {chromium} = require('playwright');
const path = require('node:path');
let browser, page;
const active = 'html[data-family-cinema-youtube-fullscreen]';
before(async () => { browser = await chromium.launch({headless: true, executablePath: process.env.FAMILY_CINEMA_TEST_BROWSER}); });
after(async () => { await browser?.close(); });
beforeEach(async () => {
  page = await browser.newPage({viewport: {width: 1280, height: 720}});
  await page.route('https://www.youtube.com/**', route => route.fulfill({contentType: 'text/html', body: '<html><body></body></html>'}));
  await page.goto('https://www.youtube.com/watch?v=LD4AF_caU60');
});
afterEach(async () => { await page?.close(); });
async function scripts() {
  await page.addStyleTag({path: path.resolve('extension/youtube-fullscreen.css')});
  // Deliberately load navigation first to exercise both adapters' key handling.
  await page.addScriptTag({path: path.resolve('extension/navigation.js')});
  await page.addScriptTag({path: path.resolve('extension/youtube-fullscreen.js')});
}
const player = '<div style="transform:translateX(40px);overflow:hidden;width:640px;height:360px"><div id="movie_player" style="width:640px;height:360px"><video style="width:640px;height:360px"></video><button class="ytp-fullscreen-button" style="position:absolute;bottom:0;right:0">Fullscreen</button></div></div>';

test('YouTube player fills kiosk viewport without a click and preserves aspect ratio', async () => {
  await page.setContent(player);
  await scripts();
  await page.waitForSelector(active);
  const box = await page.locator('#movie_player').boundingBox();
  assert.deepEqual(box, {x: 0, y: 0, width: 1280, height: 720});
  assert.equal(await page.locator('video').evaluate(v => getComputedStyle(v).objectFit), 'contain');
  await page.setViewportSize({width: 1920, height: 1080});
  assert.deepEqual(await page.locator('#movie_player').boundingBox(), {x: 0, y: 0, width: 1920, height: 1080});
});

test('late player loads fullscreen; Escape exits, F reenters, and click exits', async () => {
  await scripts();
  assert.equal(await page.locator(active).count(), 0);
  await page.evaluate(html => { document.body.innerHTML = html; }, player);
  await page.waitForSelector(active);
  await page.keyboard.press('Escape');
  assert.equal(await page.locator(active).count(), 0);
  assert.equal(await page.locator('[data-family-cinema-fullscreen-ancestor]').count(), 0);
  assert.equal(await page.locator('#movie_player').evaluate(v => v.offsetWidth), 640);
  await page.evaluate(() => document.dispatchEvent(new Event('yt-navigate-finish', {bubbles: true})));
  await page.waitForTimeout(50);
  assert.equal(await page.locator(active).count(), 0);
  await page.keyboard.press('f');
  await page.waitForSelector(active);
  await page.locator('.ytp-fullscreen-button').click();
  assert.equal(await page.locator(active).count(), 0);
});

test('next video defaults to fullscreen again; non-watch pages restore layout', async () => {
  await page.setContent(player);
  await scripts();
  await page.keyboard.press('Escape');
  await page.evaluate(() => { history.pushState({}, '', '/watch?v=uME8Af9wnC8'); window.dispatchEvent(new Event('yt-navigate-finish')); });
  await page.waitForSelector(active);
  await page.evaluate(() => { history.pushState({}, '', '/results?search_query=bluey'); window.dispatchEvent(new Event('yt-navigate-finish')); });
  await page.waitForSelector(active, {state: 'detached'});
  assert.equal(await page.locator('[data-family-cinema-fullscreen-ancestor]').count(), 0);
});

test('typing F in a text field does not toggle the player', async () => {
  await page.setContent(player);
  await scripts();
  await page.keyboard.press('Escape');
  await page.evaluate(() => { const input = document.createElement('input'); document.body.append(input); input.focus(); });
  await page.keyboard.type('f');
  assert.equal(await page.locator('input').inputValue(), 'f');
  assert.equal(await page.locator(active).count(), 0);
});
