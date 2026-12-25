// Steve Cards on a phone: when the Home Screen icon is opened and the Mac cannot be reached, say so plainly instead of a blank page.
// Nothing is kept here, so the app can never show an old copy of itself.
const OFF = `<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><title>Steve Cards</title>
<body style="margin:0;background:#14110f;color:#f6f1e3;font:16px/1.4 -apple-system,Roboto,sans-serif;display:grid;place-items:center;height:100vh">
<div style="max-width:300px;padding:24px;text-align:center"><b style="font-size:23px">Can't reach the card helper</b>
<p style="color:#b3a998">Start "Start phone app" on the Mac, and put this phone on the same Wi-Fi as the Mac.</p>
<button onclick="location.reload()" style="margin-top:8px;min-height:46px;padding:0 22px;border-radius:10px;border:0;background:#ffd21f;color:#14110f;font:700 16px -apple-system,Roboto,sans-serif">Try again</button></div>`;
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));
self.addEventListener('fetch', e => {
  if (e.request.mode === 'navigate') e.respondWith(fetch(e.request).catch(() => new Response(OFF, {headers: {'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store'}})));
});
