// A same-origin, transaction-specific channel works even when the provider severs opener.
(() => {
  const params = new URLSearchParams(location.search);
  history.replaceState(null, '', location.pathname);
  const state = params.get('state');
  if (window !== top || !/^[A-Za-z0-9_-]{43}$/.test(state || '') || params.getAll('state').length !== 1) return;
  const channel = new BroadcastChannel('fura-oauth-' + state);
  const code = !params.has('error') && params.getAll('code').length === 1 ? params.get('code') : '';
  channel.postMessage({state,code});
  channel.close();
  window.close();
})();
