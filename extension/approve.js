// A trusted keyboard event opens an extension-owned confirmation screen.
addEventListener('keydown', event => {
  if (event.key !== 'F7' || !event.isTrusted || event.repeat) return;
  event.preventDefault();
  event.stopImmediatePropagation();
  chrome.runtime.sendMessage({op: 'configure-title', name: document.title}, result => {
    if (chrome.runtime.lastError || !result?.ok) {
      alert(result?.message || 'Family Cinema configuration is unavailable.');
    }
  });
}, true);
