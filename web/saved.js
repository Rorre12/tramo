// A trip that goes with you: what is kept in the phone, and what happens to a notice while nobody can read a newer one.
import { api, leavingFrom, startOf, when } from './common.js'
import { t } from './words.js'

/** Browsers only keep pages that came by a safe address (https, or this same computer). */
export const canSave = isSecureContext && 'serviceWorker' in navigator && 'caches' in globalThis

export function createSaved(store) {
  let list = store.read('saved', {}) // { place: when its notices were read }
  const keep = () => store.write('saved', list)
  if (canSave && Object.keys(list).length) navigator.serviceWorker.register('sw.js').catch(() => {})
  return {
    at: id => list[id],
    trips: () => Object.keys(list),
    starts: () => Object.keys(list).map(startOf),
    async save(id) {
      await navigator.serviceWorker.register('sw.js')
      await navigator.serviceWorker.ready
      if (!navigator.serviceWorker.controller) await new Promise(done => { navigator.serviceWorker.addEventListener('controllerchange', done, { once: true }); setTimeout(done, 3000) })
      const from = leavingFrom(startOf(id)), [board] = await Promise.all([api('/board' + from), api('/trips/' + id), api('/places' + from), api('/rain' + from)])
      if (board.saved || !await caches.match(new URL('api/trips/' + id, document.baseURI).href)) throw new Error('not kept')
      // The letters were asked for before there was anybody to keep them
      const letters = [...document.querySelectorAll('link[rel=stylesheet][href^="https://fonts."]')].map(l => l.href).concat(performance.getEntriesByType('resource').map(r => r.name).filter(name => name.startsWith('https://fonts.gstatic.com/')))
      await Promise.all(letters.map(url => fetch(url).catch(() => {})))
      list = { ...list, [id]: board.now }; keep()
    },
    /** Each time a kept trip is opened with a connection, what is kept is newer. */
    seen(id, at) { if (list[id]) { list[id] = at; keep() } },
    async drop(id) {
      const { [id]: _, ...rest } = list
      list = rest; keep()
      if (Object.keys(rest).length) return void (await caches.open('tramo:' + new URL('./', document.baseURI).href)).delete(new URL('api/trips/' + id, document.baseURI).href)
      await (await navigator.serviceWorker.getRegistration())?.unregister()
      await caches.delete('tramo:' + new URL('./', document.baseURI).href)
    },
  }
}
export const savedText = (at, now) => t`Guardado ${when(at, now)}`

const SEVERITY = ['none', 'open', 'caution', 'unconfirmed', 'one_lane', 'closed']
/** Notices also expire without a connection. An expired closure is not an open road: it is a closure that nobody has
    confirmed. Returns whether something changed. */
export function grow(board, trip) {
  const now = Date.now() / 1000 + (board.ahead ?? 0), due = board.events.filter(e => !e.expired && e.expires_at <= now)
  if (!due.length) return false
  for (const e of due) { e.expired = true; e.state = 'unconfirmed' }
  board.events = board.events.filter(e => !(e.expired && e.status === 'open'))
  const worst = events => events.reduce((state, e) => SEVERITY.indexOf(e.state) > SEVERITY.indexOf(state) ? e.state : state, 'none')
  for (const way of trip?.ways ?? []) way.state = worst(board.events.filter(e => way.events.includes(e.event)))
  for (const [id, mark] of Object.entries(board.trips)) mark.state = worst(board.events.filter(e => e.trips.includes(id)))
  return true
}
