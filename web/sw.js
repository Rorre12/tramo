// What keeps Tramo working without a connection. It is only installed when somebody asks to take a trip along.
// The network always goes first: a notice from this morning is never shown if there is a newer one to be had.
const NAME = 'tramo:' + registration.scope, FONTS = /^https:\/\/fonts\.(googleapis|gstatic)\.com$/
const FILES = ['./', 'style.css', 'icon.svg', 'manifest.webmanifest', 'app.js', 'car.js', 'common.js', 'en.js', 'far.js', 'herons.js', 'hours.js', 'labels.js', 'land.js', 'motion.js', 'passage.js', 'places.js', 'qr.js',
  'rain.js', 'ride.js', 'saved.js', 'scene.js', 'search.js', 'settings.js', 'share.js', 'signal.js', 'sky.js', 'theme.js', 'way.js', 'words.js', 'vendor/planck/planck.mjs']
const KEPT = /^(|api\/(board|places|rain|trips\/[a-z0-9-]+)|[\w-]+\.(js|css|svg|webmanifest)|vendor\/planck\/[\w.]+)$/ // the panel, the map and everything else pass by
const PATIENCE = 6000 // on the road a request can hang forever: after this, what was kept

addEventListener('install', event => event.waitUntil(caches.open(NAME).then(cache => cache.addAll(FILES)).then(() => skipWaiting())))
addEventListener('activate', event => event.waitUntil(clients.claim()))
addEventListener('fetch', event => {
  const { request } = event, url = new URL(request.url)
  if (request.method !== 'GET') return
  if (FONTS.test(url.origin)) return event.respondWith(caches.open(NAME).then(async cache => await cache.match(request.url) ?? fetch(request).then(fresh => { if (fresh.ok) cache.put(request.url, fresh.clone()); return fresh })))
  const path = url.href.startsWith(registration.scope) ? url.pathname.slice(new URL(registration.scope).pathname.length) : null
  if (path !== null && KEPT.test(path) && !path.startsWith('editor')) event.respondWith(answer(event, url.origin + url.pathname + (url.searchParams.has('from') ? '?from=' + url.searchParams.get('from') : '')))
})

async function answer(event, key) {
  const cache = await caches.open(NAME)
  const fresh = fetch(event.request).then(async response => { if (response.status >= 500) throw new Error('the server is down'); if (response.ok) await cache.put(key, response.clone()); return response })
  event.waitUntil(fresh.catch(() => {}))
  const old = () => cache.match(key).then(kept => kept && marked(kept))
  try {
    return await Promise.race([fresh, new Promise((_, late) => setTimeout(late, PATIENCE))])
  } catch {
    return await old() ?? fresh.catch(() => Response.error())
  }
}
/** The page has to know that this is not from now. */
function marked(kept) {
  const headers = new Headers(kept.headers)
  headers.set('X-Tramo-Saved', '1')
  headers.delete('Content-Encoding') // it was already unpacked
  return new Response(kept.body, { status: kept.status, headers })
}
