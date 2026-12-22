import * as maplibregl from '/vendor/maplibre/maplibre-gl.mjs'
import { STATE, ago, api, dayName, el, hour, icon, when } from '/common.js'

const $ = id => document.getElementById(id)
const css = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim()
const REFRESH = 20_000

let trips = [], board = null, current = null, mapReady = false, pin = null, markers = []

const map = new maplibregl.Map({
  container: 'map', style: 'https://tiles.openfreemap.org/styles/positron',
  center: [-93.12, 16.9], zoom: 8, attributionControl: { compact: true, customAttribution: 'Carreteras: INEGI' },
})
map.addControl(new maplibregl.NavigationControl({ showCompass: false }))

const line = (coordinates, properties = {}) => ({ type: 'Feature', properties, geometry: { type: 'LineString', coordinates } })
const collection = features => ({ type: 'FeatureCollection', features })

map.on('load', () => {
  map.addSource('trip', { type: 'geojson', data: collection([]) })
  map.addSource('events', { type: 'geojson', data: collection([]) })
  const round = { 'line-cap': 'round', 'line-join': 'round' }
  map.addLayer({ id: 'casing', type: 'line', source: 'trip', layout: round, paint: { 'line-color': '#fff', 'line-width': 8 } })
  map.addLayer({ id: 'trip', type: 'line', source: 'trip', layout: round, filter: ['get', 'posts'], paint: { 'line-color': css('--road'), 'line-width': 4 } })
  // Links have no kilometre posts: dashed, so nobody expects an exact place there.
  map.addLayer({ id: 'links', type: 'line', source: 'trip', filter: ['!', ['get', 'posts']], paint: { 'line-color': css('--road'), 'line-width': 3, 'line-dasharray': [2, 1.5] } })
  map.addLayer({ id: 'events', type: 'line', source: 'events', layout: round, paint: { 'line-color': ['get', 'color'], 'line-width': 8 } })
  mapReady = true
  if (current) { drawTrip(); drawEvents() }
})

function drawTrip() {
  const trip = trips.find(t => t.id === current)
  map.getSource('trip').setData(collection(trip.sections.map(s => line(s.line, { posts: Boolean(s.road) }))))
  const box = new maplibregl.LngLatBounds()
  trip.sections.forEach(s => s.line.forEach(p => box.extend(p)))
  map.fitBounds(box, { padding: 48, animate: !matchMedia('(prefers-reduced-motion: reduce)').matches })
}

const eventsOf = trip => board.events.filter(e => e.trips.includes(trip))

function drawEvents() {
  const events = eventsOf(current)
  map.getSource('events').setData(collection(events.map(e => line(e.line, { color: css(`--${e.state}`) }))))
  markers.forEach(m => m.remove())
  markers = events.map(e => {
    const node = el('button', { class: `marker ${e.state}`, type: 'button', 'aria-label': `${STATE[e.state]}: ${e.where}`, onclick: () => showOnMap(e) }, icon(e.state))
    return new maplibregl.Marker({ element: node }).setLngLat(e.point ?? e.line[Math.floor(e.line.length / 2)]).addTo(map)
  })
}

function showOnMap(event) {
  if (event.point) map.flyTo({ center: event.point, zoom: 13 })
  else map.fitBounds(event.line.reduce((box, p) => box.extend(p), new maplibregl.LngLatBounds()), { padding: 60 })
  if (innerWidth < 800) $('map').scrollIntoView({ block: 'center' })
}

function tripButtons() {
  $('trips').replaceChildren(...trips.map(trip => {
    const { state } = board.trips[trip.id]
    return el('button', { type: 'button', 'aria-pressed': String(trip.id === current), onclick: () => choose(trip.id) },
      el('strong', {}, trip.name), el('span', { class: `state ${state}` }, icon(state), STATE[state]))
  }))
}

function noticeCard(event) {
  return el('article', { class: `notice ${event.state}` },
    el('h3', { class: `state ${event.state}` }, icon(event.state), STATE[event.state]),
    el('p', { class: 'where' }, event.where, event.approximate ? ' (lugar aproximado: faltan postes)' : ''),
    el('p', {}, event.text),
    el('p', { class: 'source' }, 'Lo dice ', el('a', { href: event.url, target: '_blank', rel: 'noopener noreferrer' }, event.source),
      `, ${when(event.published_at, board.now)} (${ago(event.published_at, board.now)}).`),
    el('p', { class: 'small' }, event.expired
      ? `El aviso (${event.status_text.toLowerCase()}) venció ${when(event.expires_at, board.now)} y nadie ha confirmado que terminó.`
      : `Vale hasta: ${when(event.expires_at, board.now)}`),
    el('button', { type: 'button', class: 'quiet', onclick: () => showOnMap(event) }, 'Ver en el mapa'),
    event.history.length ? el('details', {}, el('summary', {}, 'Antes'),
      el('ul', {}, ...event.history.map(n => el('li', {}, `${when(n.published_at, board.now)}: ${n.status_text}, ${n.where}. `,
        el('a', { href: n.url, target: '_blank', rel: 'noopener noreferrer' }, 'Fuente'))))) : null)
}

const ANSWER = {
  closed: 'No salgas sin revisar: hay un cierre total.', one_lane: 'Se pasa, pero por un solo carril.',
  caution: 'Hay un aviso de precaución.', unconfirmed: 'Hubo un aviso y no sabemos si terminó.',
  open: 'La fuente oficial dice que ya reabrió.', none: 'No tenemos avisos de esta carretera.',
}

function answer() {
  const trip = trips.find(t => t.id === current), { state } = board.trips[current], events = eventsOf(current)
  $('answer').replaceChildren(
    el('p', { class: 'route' }, `Tuxtla a ${trip.name}, ${trip.km} km`),
    el('h2', { class: `state ${state}` }, icon(state), ANSWER[state]),
    state === 'none' ? el('p', {}, 'Eso no confirma que esté abierta: solo que no hemos registrado un aviso oficial.') : '',
    ...events.map(noticeCard))
}

async function weather() {
  const asked = current
  const data = await api(`/trips/${asked}/weather`).catch(() => null)
  if (asked !== current) return
  const { days = [], front } = data ?? {}
  $('weather').replaceChildren(...days.length ? [
    el('h2', {}, 'Lluvia según tu hora de salida'),
    el('ul', {}, ...days.map(({ date, most, best }) => el('li', {}, el('strong', {}, dayName(date), ': '),
      best ? `hay menos lluvia si sales a las ${hour(best.at)} (${best.rain_chance ? `${Math.round(best.rain_chance)} % en ${best.worst}` : 'nada pronosticado'}).`
        : most ? `${Math.round(most)} % de lluvia a cualquier hora.` : 'sin lluvia pronosticada en el camino.'))),
    el('p', { class: 'small' }, 'Pronóstico por hora del SMN en cada pueblo, a la hora en que pasarías. No dice si la carretera está abierta.')] : [],
  ...front ? [el('h2', {}, 'Frente frío'), ...front.mentions.map(m => el('p', {}, m.text)),
    el('p', { class: 'small' }, el('a', { href: front.url, target: '_blank', rel: 'noopener noreferrer' }, `Aviso ${front.number} del SMN`), `, ${when(front.issued_at, board.now)}`)] : [])
}

function reports() {
  const groups = board.reports.filter(r => r.trip === current)
  $('reports').replaceChildren(...groups.length ? [el('h2', {}, 'Lo que cuentan viajeros'),
    el('p', { class: 'small' }, 'No es oficial y no cambia el estado del viaje.'),
    el('ul', {}, ...groups.map(g => el('li', {}, `${g.text}, cerca de ${g.near}. ${g.people === 1 ? '1 persona' : `${g.people} personas`}, ${ago(g.at, board.now)}.`)))] : [])
}

function sourceStatus() {
  $('sources').replaceChildren(...board.replay ? [] : Object.values(board.sources).map(s => el('p', {},
    `${s.name}: `, s.error ? el('strong', {}, s.error) : s.read_at ? `leído ${ago(s.read_at, board.now)}` : 'todavía sin leer')))
}

function choose(id) {
  current = id
  history.replaceState(null, '', '#' + id)
  pin?.remove()
  $('found').textContent = ''
  tripButtons(); answer(); reports(); weather()
  if (mapReady) { drawTrip(); drawEvents() }
}

let shown = ''
async function refresh() {
  try {
    board = await api('/board')
    $('problem').hidden = true
  } catch {
    $('problem').textContent = 'No pudimos actualizar. Lo que ves puede ser viejo: confirma con Protección Civil.'
    $('problem').hidden = false
    return
  }
  $('replay').hidden = !board.replay
  sourceStatus()
  // Redraw only when something changed, so open details and focus are kept.
  const next = JSON.stringify([board.events, board.trips, board.reports, Math.floor(board.now / 60)])
  if (current && next !== shown) {
    const focused = document.activeElement?.closest('#trips, #answer')
    const open = document.querySelector('#answer details')?.open
    if (!focused || !JSON.parse(shown || '[[]]')[0] || JSON.stringify(JSON.parse(shown)[0]) !== JSON.stringify(board.events)) {
      tripButtons(); answer(); reports()
      if (open) document.querySelector('#answer details')?.setAttribute('open', '')
      if (mapReady) drawEvents()
      shown = next
    }
  }
}

$('find').addEventListener('submit', async event => {
  event.preventDefault()
  pin?.remove()
  const { understood, places } = await api(`/trips/${current}/find?q=${encodeURIComponent($('km').value)}`).catch(() => ({ understood: [], places: [] }))
  const place = places[0]
  if (!place) {
    $('found').textContent = understood.length ? 'Ese kilómetro queda fuera de los postes que conocemos de este viaje.' : 'Escríbelo así: km 86+400'
    return
  }
  $('found').textContent = `${place.name}${place.approximate ? '. Lugar aproximado: faltan postes cerca' : ''}.`
  pin = new maplibregl.Marker({ color: css('--ink') }).setLngLat(place.point).addTo(map)
  showOnMap(place)
})

const [data] = await Promise.all([api('/trips'), refresh()])
trips = data.trips
if (board) choose(trips.some(t => t.id === location.hash.slice(1)) ? location.hash.slice(1) : 'pichucalco')
setInterval(() => board && current ? refresh() : location.reload(), REFRESH)
addEventListener('hashchange', () => trips.some(t => t.id === location.hash.slice(1)) && choose(location.hash.slice(1)))
