chrome.runtime.onMessage.addListener((message, sender, reply) => {
  if (message?.op !== 'configure-title' || sender.frameId !== 0 || !sender.tab) return;
  const url = new URL(sender.url);
  const hosts = ['www.netflix.com', 'www.primevideo.com', 'www.amazon.it', 'www.amazon.com', 'www.youtube.com'];
  if (url.protocol !== 'https:' || !hosts.includes(url.hostname)) return;
  chrome.runtime.sendNativeMessage('family_cinema', {op: 'catalog-list'}, result => {
    if (chrome.runtime.lastError || !result?.ok) {
      reply({ok: false, message: result?.message || 'Parent configuration is unavailable. Reinstall the updated Family Cinema package.'});
      return;
    }
    const query = new URLSearchParams({url: sender.url, name: String(message.name || '').slice(0, 80)});
    chrome.tabs.update(sender.tab.id, {url: chrome.runtime.getURL('configuration.html') + '?' + query});
    reply({ok: true});
  });
  return true;
});
