const $ = id => document.getElementById(id);
function call(message) {
  return new Promise((resolve, reject) => {
    chrome.runtime.sendNativeMessage('family_cinema', message, result => {
      if (chrome.runtime.lastError) reject(new Error('Configuration unavailable. Reinstall the updated Family Cinema package.'));
      else if (!result?.ok) reject(new Error(result?.message || 'Operation denied.'));
      else resolve(result);
    });
  });
}
async function load() {
  const result = await call({op: 'catalog-list'});
  $('controls').disabled = false;
  $('titles').replaceChildren();
  for (const title of result.titles) {
    const row = document.createElement('article');
    const name = document.createElement('input');
    name.value = title.name;
    name.maxLength = 80;
    name.setAttribute('aria-label', 'Name for ' + title.name);
    const detail = document.createElement('p');
    detail.textContent = title.provider + ' · ' + title.url;
    const rename = document.createElement('button');
    rename.textContent = 'Rename';
    rename.onclick = () => mutate({op:'catalog-rename', id:title.id, name:name.value}, 'Title renamed.');
    const remove = document.createElement('button');
    remove.textContent = 'Remove';
    remove.onclick = () => {
      if (confirm('Remove “' + title.name + '” from the whitelist?')) {
        mutate({op:'catalog-remove', id:title.id}, 'Title removed.');
      }
    };
    row.append(name, detail, rename, remove);
    $('titles').append(row);
  }
  if (!result.titles.length) $('titles').textContent = 'No approved titles yet.';
}
async function mutate(message, success) {
  $('controls').disabled = true;
  try {
    await call(message);
    await load();
    $('status').textContent = success;
  } catch (error) {
    $('status').textContent = error.message;
  } finally {
    $('controls').disabled = false;
  }
}
$('add').onsubmit = event => {
  event.preventDefault();
  mutate({op:'catalog-add', provider:$('provider').value, name:$('name').value, url:$('url').value}, 'Added to whitelist. F10 returns to the launcher.');
};
$('back').onclick = () => history.back();
const query = new URLSearchParams(location.search);
$('name').value = query.get('name') || '';
$('url').value = query.get('url') || '';
try {
  const url = new URL($('url').value);
  if (url.hostname === 'www.netflix.com') {
    $('provider').value = 'netflix';
    const match = url.pathname.match(/^\/(?:[a-z]{2}\/)?title\/([0-9]{5,12})$/);
    if (match) $('url').value = 'https://www.netflix.com/browse?jbv=' + match[1];
  } else if (url.hostname === 'www.youtube.com') $('provider').value = 'youtube';
  else $('provider').value = 'prime';
} catch (_) { /* Empty manual entry. */ }
load().then(() => { $('status').textContent = 'Parent session active. Review the title and URL before adding.'; })
  .catch(error => { $('status').textContent = error.message; });
// Up/down moves between controls; text editing and select arrows stay native.
document.addEventListener('keydown', event => {
  const editing = event.target.matches('input,textarea,select') || event.target.isContentEditable;
  if (event.key === 'BrowserBack' || (['Escape', 'Backspace'].includes(event.key) && !editing)) {
    event.preventDefault();
    history.back();
    return;
  }
  if (!['ArrowUp', 'ArrowDown'].includes(event.key) || event.target.tagName === 'SELECT') return;
  const controls = [...document.querySelectorAll('button,input,select')].filter(el => !el.matches(':disabled'));
  const index = controls.indexOf(document.activeElement);
  const next = (index + (event.key === 'ArrowDown' ? 1 : -1) + controls.length) % controls.length;
  controls[next]?.focus();
  event.preventDefault();
});
