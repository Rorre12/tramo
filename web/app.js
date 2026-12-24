// The page: which trip, which way, which hour, and who has to know when one of them changes.
import { STATE, ago, api, dateOf, dayName, dayWord, dot, duration, el, hour, icon, link, number, people, put, shortHour, stampOf, startName, startOf, leavingFrom, when } from './common.js'
import { FAR_NOTE, farRows, farText } from './far.js'
import { createHours } from './hours.js'
import { createLabels } from './labels.js'
import { animate, calm, clamp, inOut, out, sheet, smooth } from './motion.js'
import { createPassage } from './passage.js'
import { createPicker } from './places.js'
import { canSave, createSaved, grow, savedText } from './saved.js'
import { createScene } from './scene.js'
import { gapText, signalRails, signalText } from './signal.js'
import { RAIN, heightAt, isDark, kmOfEvent, passing, prepare, risks, strength, sunAt } from './way.js'

const $ = id => document.getElementById(id)
const wide = matchMedia('(min-width: 960px)'), beside = matchMedia('(min-width: 960px) and (max-height: 859px)') // the hours go under the window, or in the column if it is low
const store = { // what you looked at stays in this phone, and works without permission to keep it
  read(key, fallback) { try { return JSON.parse(localStorage.getItem('tramo.' + key)) ?? fallback } catch { return fallback } },
  write(key, value) { try { localStorage.setItem('tramo.' + key, JSON.stringify(value)) } catch { /* private mode */ } },
}

const saved = createSaved(store)
let board = null, places = [], starts = [], start = 'tuxtla', trip = null, way = null, chosen = null, leaving = 0, riding = null, picker = null, passage = null, rain = null

// ---- Pieces

const scene = createScene({
  canvas: $('land'), over: $('over'),
  onsky: text => document.body.classList.toggle('sky-dark', text.dark),
  onmove: w => labels.move(w),
  onplace(at) { const on = dragging || Boolean(riding); if (passage?.shown) passage.map?.here(at, on); else if (on) labels.here(at, true) },
})
const labels = createLabels({ box: $('labels'), scene, onsign: event => { open(event) } })
const hours = createHours({
  box: $('hours'),
  onmove(at) { leaving = at; scene.setHour(at); passage?.hour(at) },
  onhour(at, moment) { chosen = at; towns(moment); risky(moment); acts(moment); if (passage?.shown) return passage.map?.hours(moment); labels.hours(way, moment); phrase(); if (dragging) labels.here(scene.here(), true) },
  onrest(at) { chosen = at; store.write('hinted', true); say(`${dayWord(at, board.now)}, sales ${dot(hour(hours.leaving))} ${hours.rainWords(hours.option(at))}`) },
})
const say = text => { $('spoken').textContent = text }
let noted = 0, lost = false
/** What went wrong, for a moment, where one is looking. */
function note(text, name = 'caution') {
  clearTimeout(noted)
  put($('note'), ...text ? [icon(name, 20), el('span', { class: name === 'down' ? 'pull' : '' }, text)] : [])
  if (text) noted = setTimeout(note, 6000)
}
/** Without a connection the notices grow old: it says from when they are, and it keeps saying it. */
function alone(value = true) {
  if (value === lost) return
  lost = value
  note(lost ? 'Te quedaste sin conexión' : '', 'offline')
  phrase(); passage.words()
}

const now = () => ({ way, trip, board, leaving, places, lost })
let settled = 0
const quiet = ms => { clearTimeout(settled); settled = setTimeout(() => { if (!held) { dragging = false; labels.here(null, false); passage.map?.here(scene.here(), false) } }, ms) }

// ---- Size: the landscape ends where the sheet begins

const REST = 2, LEAST = 3 // of the sheet: with the bar of hours, and only with the clock. 0 is whole and 1 the half.
let tab = null, tall = 0
const asRest = () => $('grip').offsetHeight + $('hours').offsetHeight + 6
const asLeast = () => { const clock = $('hours').querySelector('.clock'); return clock ? $('grip').offsetHeight + clock.offsetTop + clock.offsetHeight + 14 : asRest() }
const rests = { land: REST, map: REST, ...store.read('rests', {}) }, view = () => passage?.shown ? 'map' : 'land' // how each view was left
tab = sheet({
  el: $('sheet'), body: $('body'), at: rests.land === LEAST ? LEAST : REST,
  stops: () => { tall = $('sheet').offsetHeight; const low = asRest(); return [0, Math.max(60, tall - Math.max(low + 190, innerHeight * .62)), tall - low, tall - Math.min(low, asLeast())] },
  onmove(y) {
    const low = tab?.stops[REST] ?? y, up = clamp((low - y) / (low || 1), 0, 1)
    $('scene').style.transform = up ? `translateY(${(-up * 6).toFixed(2)}%) scale(${(1 + up * .03).toFixed(4)})` : ''
    document.body.style.setProperty('--up', up.toFixed(3))
    if (tab && y >= low) { const foot = tall - Math.min(y, tab.stops[LEAST]); document.body.style.setProperty('--low', foot.toFixed(1) + 'px'); scene.sink(Math.max(240, scene.size.H - foot)) }
  },
  onlevel(i) {
    $('grip').setAttribute('aria-expanded', String(i < REST)); document.body.dataset.level = i; rest()
    if (wide.matches || i < REST) return
    if (rests[view()] !== i) { rests[view()] = i; store.write('rests', rests) }
    if (i === LEAST) { store.write('pulled', true); if ($('note').querySelector('.pull')) note() }
    passage?.fit(); if (way && !passage?.shown) phrase()
  },
})
/** Out of the way, as each view was left. */
const settle = () => { if (!wide.matches && tab.level < REST) tab.go(rests[view()]) }
$('body').addEventListener('focusin', e => { // with a keyboard or a screen reader the sheet opens by itself
  if (wide.matches || tab.level === 0 || !e.target.matches(':focus-visible')) return
  tab.go(0); requestAnimationFrame(() => e.target.scrollIntoView({ block: 'nearest' }))
})
$('hours').addEventListener('focusin', e => { if (!wide.matches && tab.level === LEAST && e.target.matches(':focus-visible') && !e.target.closest('.clock')) tab.go(REST) })
$('hours').addEventListener('click', e => { if (!e.target.closest('.clock') || e.target.closest('button')) return; if (wide.matches) solo() && widen(); else tab.go(tab.level === LEAST ? REST : LEAST) }) // the clock folds and unfolds the bar
$('grip').addEventListener('click', () => tab.go(tab.level === 0 ? REST : tab.level - 1))
$('grip').addEventListener('keydown', e => { const by = { ArrowUp: -1, ArrowDown: 1 }[e.key]; if (by) { e.preventDefault(); tab.go(clamp(tab.level + by, 0, LEAST)) } })
// On a wide screen it is the column that goes away
const solo = () => document.body.classList.contains('solo')
function sideFace() { put($('widen'), icon(solo() ? 'unfold' : 'fold', 22)); $('widen').setAttribute('aria-label', solo() ? 'Mostrar los detalles' : 'Ocultar los detalles y ver más grande') }
function widen() {
  const turn = () => { document.body.classList.toggle('solo'); sideFace(); measure() }
  store.write('solo', !solo())
  !calm.matches && document.startViewTransition ? document.startViewTransition(turn) : turn()
}
document.body.classList.toggle('solo', store.read('solo', false)); sideFace()
$('widen').addEventListener('click', widen)
/** What nobody sees does not spend battery. */
function rest() { const covered = document.hidden || !wide.matches && tab?.level === 0; scene.pause(covered || passage?.landed === true); passage?.pause(covered) }
document.addEventListener('visibilitychange', () => { rest(); if (!document.hidden) refresh() })
function measure() {
  tab.resize(wide.matches)
  const box = $('window').getBoundingClientRect(), foot = low()
  scene.resize(box.width, box.height, Math.max(240, box.height - foot), wide.matches)
  document.body.style.setProperty('--low', foot + 'px')
  if (way) { labels.choose(way); written() }
  passage?.resize()
}
new ResizeObserver(measure).observe($('window')); new ResizeObserver(measure).observe($('hours'))
for (const query of [wide, beside]) query.addEventListener('change', measure)
for (const type of ['pointerdown', 'pointermove', 'keydown', 'wheel', 'touchstart']) addEventListener(type, () => { scene.touch(); idle() }, { passive: true })
let waiting = 0
/** What can be prepared waits until nobody is touching anything. */
function idle() { clearTimeout(waiting); waiting = setTimeout(() => document.hidden || riding || $('picker').open || !trip ? idle() : passage.ahead(), 2500) }

// ---- The other view: the same trip on the live map

const low = () => wide.matches ? beside.matches && !solo() ? 22 : $('hours').offsetHeight + 34 : tab?.level === LEAST ? asLeast() : asRest()
passage = createPassage({
  scene, store, note, forecast: () => rain, state: now,
  nodes: { window: $('window'), stage: $('scene'), land: $('land'), box: $('map'), tiles: $('tiles'), flip: $('flip'), tools: $('tools'), legend: $('legend') },
  room(whole) { // the free part of the window: signs and names also need theirs
    const box = $('window').getBoundingClientRect(), short = box.height - low() < 450
    const top = $('ways').getBoundingClientRect().bottom - box.top + (whole ? 34 : !board.events.length ? short ? 28 : 34 : short ? 50 : 66)
    return wide.matches ? { top: top + 6, left: 90, right: 130, bottom: low() + 90 } : { top, left: whole ? 22 : 54, right: whole ? 22 : 54, bottom: low() + (whole ? 90 : short ? 116 : 130) }
  },
  onchange(shown, done) {
    if (!done) { if (riding) riding.abort(); dragging = false; if (!wide.matches && tab.level !== rests[view()]) tab.go(rests[view()]); labels.leave(); if (!shown) { wanted = null; labels.here(null, false); labels.hours(way, leaving); phrase() } }
    else if (!shown) { labels.choose(way); labels.enter(); phrase() }
    else arrived()
    controls(); rest()
  },
  onplace: id => choose(id), onway: w => take(w), onsign: event => open(event),
  onkm(km) { if (km == null) return quiet(1800); dragging = true; clearTimeout(settled); if (riding) riding.abort(); scene.putAt(km) },
})

// ---- On the landscape: the finger takes the van along the road

let dragging = false, held = null
$('scene').addEventListener('pointerdown', e => { if (e.isPrimary && !e.button && !riding && way && !e.target.closest('button')) held = { id: e.pointerId, x: e.clientX, y: e.clientY, left: $('window').getBoundingClientRect().left } })
$('scene').addEventListener('pointermove', e => {
  if (e.pointerId !== held?.id) return
  if (!dragging) {
    if (Math.abs(e.clientX - held.x) < 7 || Math.abs(e.clientX - held.x) < Math.abs(e.clientY - held.y)) return
    dragging = true; $('scene').setPointerCapture(e.pointerId)
  }
  scene.goTo(scene.kmAt(e.clientX - held.left), .16)
})
for (const type of ['pointerup', 'pointercancel']) $('scene').addEventListener(type, e => {
  if (e.pointerId !== held?.id) return
  if (!dragging && type === 'pointerup') { dragging = true; scene.goTo(scene.kmAt(e.clientX - held.left), .55) }
  held = null
  quiet(2600)
})

// ---- Texts over the sky

function swap(node, text) {
  if (node.textContent === text) return
  node.textContent = text
  if (!calm.matches) node.animate([{ opacity: .2, transform: 'translateY(5px)' }, { opacity: 1, transform: 'none' }], { duration: 200, easing: 'cubic-bezier(.2,.8,.2,1)' })
}
/** What has not been read for too long, in words. It is always told: without a reading, silence says even less. */
function unread() {
  const since = s => s.read_at ? ` desde ${ago(s.read_at, board.now)}` : '', { bulletins, forecast, fronts, instagram } = board.sources, pc = [instagram, bulletins].find(s => s?.late)
  return board.replay ? {} : {
    bulletins: pc && `No hemos podido leer ${pc === instagram ? 'el Instagram de' : 'a'} Protección Civil${since(pc)}. Puede haber un cierre que no conocemos.`,
    forecast: forecast.late && `No hemos podido leer el pronóstico del SMN${since(forecast)}.${forecast.read_at ? ' La lluvia que ves es de esa lectura.' : ''}`,
    fronts: fronts.late && `No hemos podido leer el aviso de frentes fríos del SMN${since(fronts)}.`,
  }
}
/** The strong rain that the SMN warns of for a day, in millimetres of that whole day. The forecast by hour can fall short of it. */
const IN_A_DAY = { 'muy fuertes': 'de 50 a 75 mm', fuertes: 'de 25 a 50 mm', intensas: 'de 75 a 150 mm', torrenciales: 'de 150 a 250 mm', extraordinarias: 'más de 250 mm' }
const storms = () => (board.front?.mentions ?? []).filter(m => m.warning)
const stormy = moment => storms().find(m => m.day === dateOf(moment))
/** 'norte', from 'lluvias torrenciales en Chiapas (norte)', and whether this way is out of there. In doubt, it is not. */
const areaOf = m => m.warning.match(/\(([^)]*)\)/)?.[1] ?? '', NORTH = 16.85, elsewhere = m => /^nor/.test(areaOf(m)) && way.stops.every(s => s.lat < NORTH)
const howStrong = m => Object.keys(IN_A_DAY).find(word => m.warning.includes(word))
/** Where the stations of Civil Protection measure rain now. What is older is not of now. */
const measured = () => (way.measured ?? []).filter(s => board.now - s.at < 2700), raining = () => measured().filter(s => s.hour_mm > 0).sort((a, b) => b.hour_mm - a.hour_mm)
const listOf = names => names.length < 2 ? names[0] : names.slice(0, -1).join(', ') + (/^h?i(?!e)/i.test(names.at(-1)) ? ' e ' : ' y ') + names.at(-1)
const shortDate = date => when(Date.parse(date + 'T12:00:00-06:00') / 1000, board.now).split(',')[0]
const ofDay = date => (day => day === 'hoy' ? 'de hoy' : 'del ' + day)(shortDate(date))
const eventsOf = way => way.events.map(id => board.events.find(e => e.event === id)).filter(Boolean)

/** A name that does not fit in one line takes the two. */
function long() {
  const box = $('where'), name = box.querySelector('b')
  if (!name) return
  box.classList.remove('long'); box.classList.toggle('long', name.scrollWidth > name.clientWidth + 1)
}
new ResizeObserver(long).observe($('where')); document.fonts?.ready.then(long)
function header() {
  $('title').textContent = `De ${startName(trip)} a ${trip.name}`
  put($('where'), el('span', {}, el('small', {}, `De ${startName(trip)} a `), el('b', {}, trip.name)), icon('down', 22))
  long()
  put($('ways'), trip.ways.length > 1 ? trip.ways.map(w => el('button', { type: 'button', class: w.kind === 'detour' ? 'detour' : '', 'aria-pressed': String(w === way), onclick: () => take(w) },
    w.kind === 'detour' ? icon('sign', 18) : w.state === 'none' ? null : el('span', { class: `dot ${w.state}` }, icon(w.state, 14), el('span', { class: 'sr' }, STATE[w.state])), `${w.name} `, el('span', {}, duration(w.minutes)))) : [])
}
/** Tells the landscape where there are words, so that they can always be read, and buttons, so that the sun does not go behind. */
function written() {
  const all = $('window').getBoundingClientRect(), range = document.createRange(), box = r => [r.left - all.left, r.top - all.top, r.right - all.left, r.bottom - all.top]
  const lines = [...$('say').querySelectorAll(':scope > h2, :scope > p')].flatMap(node => { range.selectNodeContents(node); return [...range.getClientRects()] }).filter(r => r.width > 2).map(box)
  const buttons = [...document.querySelectorAll(riding ? '.bar-top > *' : '.bar-top > *, .ways > *, .say > button')].map(n => n.getBoundingClientRect()).filter(r => r.width).map(box)
  if (riding || !lines.length) return scene.write(null, buttons)
  scene.write([0, 1, 2, 3].map(i => Math[i < 2 ? 'min' : 'max'](...lines.map(l => l[i]))), [...lines, ...buttons])
}
document.fonts?.ready.then(() => way && written())
const RAINS = ['sun', 'drizzle', 'rain', 'rain']
/** Two answers, always in the same place: how the road is and what weather waits on it. */
function phrase() {
  const box = $('say'), events = eventsOf(way), worst = events.find(e => e.state === way.state), told = worst ? null : way.said?.[0], option = hours.option(chosen)
  const key = trip.id + way.name + way.state + (told?.url ?? '')
  if (box.dataset.key !== key) {
    box.dataset.key = key; box.className = `say ${way.state}`
    put(box, worst ? el('button', { type: 'button', class: `state ${way.state}`, onclick: () => open(worst) }, icon(way.state, 26), el('span', {}, el('b', {}, STATE[way.state]), el('small', {}, `${worst.source}, ${when(worst.published_at, board.now)}`)), icon('right', 20))
      : told ? el('button', { type: 'button', class: 'state warns', onclick: () => reveal('fold-civil') }, icon('shield', 26), el('span', {}, el('b', {}, 'Reportan daños'), el('small', {}, `Protección Civil, ${shortDate(told.date)}`)), icon('right', 20)) : null,
      el('h2', {}), el('p', {}), el('button', { type: 'button', class: 'air-card', onclick: () => reveal(stormy(hours.leaving) ? 'fold-front' : 'fold-towns') }, icon('sun', 22), el('span', {}, el('b', {}), el('small', {}))))
    if (!calm.matches) [...box.children].forEach((n, i) => n.animate([{ opacity: 0, transform: 'translateY(14px)' }, { opacity: 1, transform: 'none' }], { duration: 420, delay: 80 * i, easing: 'cubic-bezier(.2,.8,.2,1)', fill: 'backwards' }))
  }
  const title = box.querySelector('h2'), line = box.querySelector('p')
  swap(title, worst ? worst.where.replace(/^.*?, km/, 'Km') : told ? `En caminos de ${listOf(told.towns)}` : 'Sin avisos')
  swap(line, lost ? `Sin conexión. Esto se leyó ${dot(when(board.read, board.now))} No sabemos qué pasó después.` : worst ? '' : unread().bulletins || (told ? 'No dice cómo está el camino ahora.' : way.kind === 'detour' ? 'No sabemos cómo está hoy este otro camino.' : 'Eso no confirma que esté abierta.'))
  line.classList.toggle('lost', lost); if (lost && !line.querySelector('svg')) line.prepend(icon('offline', 17))

  const card = box.querySelector('.air-card'), [main, more] = card.querySelectorAll('b, small'), level = option ? strength(option.rain_mm) : 0, storm = stormy(hours.leaving)
  const rain = option?.worst ? `${RAIN[level]} en ${option.worst}` : option ? 'Sin lluvia en el camino' : 'Sin pronóstico para esa hora'
  const over = option ? risks(way, hours.leaving) : [], wet = hours.leaving - board.now < 3600 ? raining()[0] : null, best = way.weather.days.map(d => d.best).find(b => b && dayWord(b.at, board.now) === dayWord(chosen, board.now))
  const drier = best && option && strength(best.rain_mm) < level && best.at >= board.now - 3600
  const away = storm && elsewhere(storm), front = storm && !away
  const face = front ? 'front' : !option ? 'none' : !level && isDark(hours.leaving) ? 'moon' : RAINS[level]
  if (card.dataset.icon !== face) { card.dataset.icon = face; card.firstChild.replaceWith(icon(face, 22)) }
  swap(main, front ? `El SMN avisa lluvias ${howStrong(storm)}` : rain)
  // On a day with a warning no hour is recommended
  swap(more, wet ? `Ahora mismo llueve en ${wet.name}` : away ? `En el ${areaOf(storm)}, lluvias ${howStrong(storm)}, avisa el SMN` : front ? `${areaOf(storm) ? `En el ${areaOf(storm)}` : 'En Chiapas'}. Por hora: ${option?.worst ? RAIN[level].toLowerCase() : option ? 'sin lluvia' : 'sin pronóstico'}` : over.length ? `Te toca en ${spots(over)}` : drier ? `Menos lluvia si sales ${shortHour(best.at)}` : '')
  card.classList.toggle('short', false)
  const r = card.getBoundingClientRect(), all = $('window').getBoundingClientRect()
  card.classList.toggle('short', scene.roof(r.left - all.left, r.right - all.left) < r.bottom - all.top + 6) // one line, not to step on the mountain
  written()
}

// ---- The sheet

const unfolded = new Set() // what was opened stays open when the data changes
/** One line that says the main thing, and the rest only for who asks. */
function fold(key, name, title, brief, ...content) {
  return el('details', { class: 'fold', id: 'fold-' + key, open: unfolded.has(key), ontoggle: e => unfolded[e.target.open ? 'add' : 'delete'](key) },
    el('summary', {}, icon(name, 22), el('span', {}, el('b', {}, title), el('small', {}, brief)), icon('down', 20)), el('div', { class: 'inside' }, ...content))
}
const listed = days => days.map(d => dayWord(Date.parse(d + 'T12:00:00-06:00') / 1000, board.now).toLowerCase()).map(d => /hoy|mañana/.test(d) ? d : 'el ' + d).join(' y ')
const capital = text => text[0].toUpperCase() + text.slice(1)
function fill() {
  const events = eventsOf(way), reports = board.reports.filter(r => r.trip === trip.id), front = board.front, missing = Object.values(unread()).filter(Boolean), times = trip.ways.map(w => w.minutes)
  const rivers = (way.rivers ?? []).filter(r => r.days.some(d => d >= dateOf(board.now)))
  put($('body'),
    missing.length ? el('section', { class: 'notice unread' }, el('h2', {}, icon('offline', 22), 'Nos falta información'), ...missing.map(text => el('p', {}, text))) : null,
    ...events.map(notice),
    el('div', { class: 'acts', id: 'acts' }, ...[['bell', 'Avísame', 'follow', askFollow], ['keep', 'Llévatelo', 'take', askSave], ['send', 'Pásalo', 'pass', askShare]].map(([name, title, kind, run]) =>
      el('button', { type: 'button', class: kind, 'aria-haspopup': 'dialog', onclick: run }, icon(name, 22), el('b', {}, title), el('small', {})))),
    el('div', { class: 'folds' },
      way.said?.length ? civil() : null,
      storms().length ? cold(front) : null,
      way.said?.length ? null : civil(),
      rivers.length ? fold('rivers', 'water', rivers.length === 1 ? `Río ${rivers[0].name} con más agua` : 'Ríos con más agua', `Más de lo común ${listed(rivers[0].days)}`,
        ...rivers.map(r => el('p', {}, `El río ${r.name}, que cruzas en el km ${Math.round(r.km)}, llevaría más agua de lo común ${dot(listed(r.days))}`)),
        el('p', { class: 'soft' }, 'Es un modelo de computadora, no una medición: no dice si se va a desbordar. “Más de lo común” es más agua que en 95 de cada 100 días. Fuente: GloFAS, de Copernicus, con datos de Open-Meteo.')) : null,
      fold('towns', 'pin', 'Pueblo por pueblo', '', el('ol', { class: 'towns', id: 'towns' })),
      trip.ways.length > 1 ? fold('ways', 'sign', 'Otros caminos', `${trip.ways.length} opciones, de ${duration(Math.min(...times))} a ${duration(Math.max(...times))}`, el('div', { class: 'choices' }, ...trip.ways.map(choice)), el('p', { class: 'soft' }, 'Tiempos sin tráfico. No sabemos cómo está hoy cada camino.')) : null,
      way.slides.length || way.floods.length ? fold('risky', 'peak', 'Derrumbes e inundaciones', '', el('div', { id: 'risky', class: 'risky' }),
        way.floods.length ? el('p', {}, el('b', {}, way.floods.length === 1 ? 'Se inunda en ' : 'Se inunda en: '), way.floods.map(f => `${f.name} (km ${Math.round(f.km)})`).join(', ') + '.') : null,
        el('p', { class: 'soft' }, 'Dicen dónde ha pasado, no si hoy hay peligro.')) : null,
      way.signal ? fold('signal', 'signal', 'Señal en el camino', signalText(way), ...signalRails(way)) : null,
      reports.length ? fold('told', 'said', 'Lo que cuentan viajeros', `${reports.length === 1 ? 'Un reporte' : `${reports.length} reportes`}, no oficial`, ...reports.map(r => el('p', {}, el('b', {}, `${r.text}, cerca de ${r.near}. `), `${people(r.people)}, ${ago(r.at, board.now)}.`)), el('p', { class: 'soft' }, 'No cambia el estado del viaje.')) : null,
      front && !storms().length ? cold(front) : null),
    el('footer', {}, el('p', {}, 'Tramo no es un sitio oficial. Antes de salir, confirma con Protección Civil.'),
      el('details', { class: 'about', open: unfolded.has('about'), ontoggle: e => unfolded[e.target.open ? 'add' : 'delete']('about') }, el('summary', {}, 'De dónde sale todo esto'),
        el('p', { id: 'read' }),
        el('p', {}, 'Avisos, comunicados y lluvia medida: Protección Civil. Pronóstico: SMN, por hora y municipio. Carreteras, distancias y tiempos: INEGI, 2026. Zonas de derrumbe: SCT e IMT, 2011. Puntos inundables: Atlas Nacional de Riesgos, 2018. Señal: CRT, 2026. Ríos grandes: GloFAS, de Copernicus, con datos de Open-Meteo; solo aparecen si llevan más agua de lo común.'),
        el('p', {}, `Montañas: la altitud real del camino, unas ${roughly(scene.taller)} veces más alta para que se note. Atrás, los cerros más altos a unos 5, 12 y 24 km al ${way.mountains.side}.`),
        el('p', {}, '¿Tienes una radio, una página o un mapa? Estos avisos también salen en ', el('a', { href: 'api/notices.atom' }, 'Atom y CAP'), ' y en ', el('a', { href: 'api/notices.geojson' }, 'GeoJSON'), '.'))))
  towns(hours.leaving); risky(hours.leaving); acts(hours.leaving); readings()
}
/** The three things to do with a trip, and what each one would do right now. */
function acts(moment) {
  const box = $('acts')
  if (!box) return
  const later = moment - board.now >= 3600, [bell, take, pass] = [...box.children].map(b => b.querySelector('small'))
  swap(bell, later ? 'antes de salir' : 'si hay un cierre'); swap(take, saved.at(trip.id) ? 'ya guardado' : 'sin señal'); swap(pass, eventsOf(way).length ? 'este aviso' : 'a quien viaja')
  take.parentNode.classList.toggle('done', Boolean(saved.at(trip.id)))
}
const card = $('card')
card.addEventListener('click', e => { if (e.target === card) card.close() })
/** A small sheet with one question. */
function ask(title, ...content) {
  put(card, el('div', { class: 'card-head' }, el('h2', { id: 'card-title', tabindex: -1 }, title), el('button', { type: 'button', class: 'x', 'aria-label': 'Cerrar', onclick: () => card.close() }, icon('close', 22))), ...content)
  if (!card.open) card.showModal()
  card.scrollTop = 0; $('card-title').focus({ preventScroll: true })
}
const option = (name, title, text, attributes) => el(attributes.href ? 'a' : 'button', { class: 'option', ...(attributes.href ? { target: '_blank', rel: 'noopener noreferrer' } : { type: 'button' }), ...attributes }, icon(name, 22), el('span', {}, el('b', {}, title), text))
/** Telegram: a message before the chosen departure, or only if there is a notice. */
function askFollow() {
  const moment = hours.leaving, later = moment - board.now >= 3600, day = dayWord(moment, board.now).toLowerCase(), start = what => `https://t.me/${board.telegram || 'tramo_chiapas_bot'}?start=${what}`
  ask('Te aviso por Telegram',
    later ? option('bell', 'Antes de salir', `Sales ${/hoy|mañana/.test(day) ? day : 'el ' + day}, ${hour(moment)} Te mando los avisos y la lluvia de tu camino.`, { href: start(`${trip.id}_${stampOf(moment)}`) }) : null,
    option('closed', 'Solo si hay un cierre', `Cuando haya un aviso del camino a ${trip.name}.`, { href: start(trip.id) }),
    later ? null : el('p', { class: 'soft' }, 'Si eliges una hora más tarde en la barra, también puedo escribirte antes de salir.'))
}
/** The trip stays in the phone, with the hour at which it was read. */
function askSave() {
  const at = saved.at(trip.id), read = board.read
  if (!canSave) return ask('Llévate tu viaje', el('p', {}, 'Este navegador no puede guardar páginas desde esta dirección. Hace falta entrar a Tramo por una dirección segura, que empiece con https.'))
  const status = el('p', { class: 'soft', role: 'status' }), main = option('keep', at ? 'Actualizar lo guardado' : 'Guardar en este teléfono', at ? `${dot(savedText(at, board.now))}` : 'Los avisos, los otros caminos y la lluvia, tal como están ahora.', { disabled: lost, async onclick() {
    main.disabled = true; status.textContent = 'Guardando…'
    try { await saved.save(trip.id); acts(hours.leaving); askSave(); say('Viaje guardado.') } catch { main.disabled = lost; status.textContent = 'No se pudo guardar. Revisa tu conexión y el espacio del teléfono.' }
  } })
  ask(at ? 'Ya va contigo' : 'Llévate tu viaje', main,
    at ? option('close', 'Quitar de este teléfono', 'Se borra lo guardado de este viaje.', { async onclick() { await saved.drop(trip.id); acts(hours.leaving); askSave() } }) : null, status,
    el('p', {}, at ? 'Sin señal, abre esta misma página.' : 'Después podrás abrir esta misma página sin señal.', ` Verás lo último que se leyó y a qué hora. El mapa necesita conexión.`),
    way.signal ? el('p', { class: 'with' }, icon('signal', 18), `Señal: ${signalText(way)}. ${gapText(way)}`) : null)
  if (lost && read) status.textContent = 'Ahora no hay conexión: no se puede actualizar.'
}
/** A picture for the chat. If there is a notice, it is about the notice. */
async function askShare() {
  const events = eventsOf(way), event = events.find(e => e.state === way.state) ?? null, about = { board, trip, way, leaving: hours.leaving, event }
  const { addressOf, drawCard, isLocal, leavingText, shareText } = await import('./share.js')
  const picture = el('canvas', { class: 'picture', role: 'img', 'aria-label': shareText(about) }), wa = text => 'https://wa.me/?text=' + encodeURIComponent(text), link = addressOf(board, trip), name = `tramo-${trip.id}.png`
  const main = el('button', { type: 'button', class: 'main', disabled: true }, icon('send', 20), el('span', {}, 'Compartir la imagen')), copy = el('button', { type: 'button', onclick: async () => { try { await navigator.clipboard.writeText(link); copy.lastChild.textContent = 'Copiado' } catch { copy.lastChild.textContent = link } } }, icon('out', 18), el('span', {}, 'Copiar'))
  ask('Pásalo', picture, main,
    el('div', { class: 'small-ones' }, copy, el('a', { href: wa(shareText(about)), target: '_blank', rel: 'noopener noreferrer' }, icon('said', 18), 'WhatsApp'), el('a', { href: wa(leavingText(about)), target: '_blank', rel: 'noopener noreferrer' }, icon('clock', 18), 'Ya salgo'), el('a', { href: 'poster.html#' + trip.id, target: '_blank', rel: 'noopener' }, icon('frame', 18), 'Cartel')),
    isLocal(link) ? el('p', { class: 'soft' }, 'Ojo: por ahora el código y el enlace solo abren en esta computadora o en su wifi.') : null)
  const blob = await drawCard(picture, about), file = new File([blob], name, { type: 'image/png' }), can = navigator.canShare?.({ files: [file] })
  main.disabled = false
  if (!can) main.lastChild.textContent = 'Descargar la imagen'
  main.addEventListener('click', async () => {
    if (can) { try { await navigator.share({ files: [file], text: shareText(about) }) } catch { /* it was closed without choosing */ } return }
    const a = el('a', { href: URL.createObjectURL(blob), download: name }); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 4000)
  })
}
/** Until when is known what the page says. */
function readings() {
  const { bulletins, forecast, instagram } = board.sources, at = s => s.read_at ? when(s.read_at, board.now) : 'todavía no'
  $('read').textContent = board.replay ? '' : dot(`Última lectura de Protección Civil: ${at(instagram ?? bulletins)}`) + ' ' + dot(`Del pronóstico: ${at(forecast)}`)
}
/** The notice of the SMN, with its own words. */
function cold(front) {
  const words = [...new Set(storms().map(howStrong))], days = [...new Set((storms().length ? storms() : front.mentions).map(m => m.day))]
  return fold('front', 'front', words.length ? `El SMN avisa lluvias ${words[0]}` : 'Frente frío', capital(listed(days)),
    ...front.mentions.map(m => el('p', {}, el('b', {}, capital(dayName(m.day)) + '. '), m.text)),
    el('p', { class: 'soft' }, link(front.url, `Aviso ${front.number} del SMN`), `, ${dot(when(front.issued_at, board.now))} `, words.length ? `Lluvias ${words.map(w => `${w}: ${IN_A_DAY[w]}`).join('; ')} en un día, según su escala.` : ''))
}
/** What Civil Protection says of this way: its bulletins, with their own words, and the rain that its stations measure. */
function civil() {
  const said = way.said ?? [], gauges = measured(), wet = raining(), latest = board.bulletins ?? []
  if (!said.length && !gauges.length && !latest.length) return null
  const brief = said.length ? `Nombra ${listOf(said[0].towns)}, ${shortDate(said[0].date)}` : wet.length ? `Ahora llueve en ${listOf(wet.map(s => s.name))}` : gauges.length ? `Sin lluvia ahora en ${gauges.length === 1 ? gauges[0].name : `sus ${gauges.length} estaciones`}` : `Su último comunicado es ${ofDay(latest[0].date)}`
  return fold('civil', 'shield', 'Protección Civil', brief,
    ...said.flatMap(b => [el('blockquote', {}, b.quotes[0]), el('p', { class: 'soft' }, link(b.url, `Comunicado ${ofDay(b.date)}`), '. No trae la hora ni dice cómo está el camino en este momento.')]),
    gauges.length ? el('ul', { class: 'gauges' }, ...gauges.map(s => el('li', { class: s.hour_mm > 0 ? 'wet' : '' }, el('span', {}, el('b', {}, s.name), el('small', {}, ago(s.at, board.now))), el('span', {}, el('b', {}, s.hour_mm > 0 ? `${s.hour_mm.toFixed(1)} mm` : 'Sin lluvia'), el('small', {}, 'en la última hora', s.day_mm >= 1 ? `, ${Math.round(s.day_mm)} mm en 24 h` : ''))))) : null,
    gauges.length ? el('p', { class: 'soft' }, 'Lo miden sus estaciones en cada pueblo, no en la carretera.') : null,
    latest.length ? el('p', { class: 'latest' }, el('b', {}, 'Sus últimos comunicados'), ...latest.map(b => el('span', {}, `${shortDate(b.date)}. `, link(b.url, b.title)))) : null)
}
const roughly = x => { const step = x < 20 ? 1 : x < 50 ? 5 : 10; return number(Math.round(x / step) * step) }
/** Who says it: the authority or, if the media quote it, a link to each one. */
const sources = e => e.voices?.length ? e.voices.flatMap((v, i) => [i ? ', ' : '', link(v.url, v.name)]) : [link(e.url, e.source)]
function notice(e) {
  const far = e.reach?.paved.places ? e.reach.paved : e.reach?.any
  return el('section', { class: `notice ${e.state}`, id: 'notice-' + e.event }, el('h2', {}, icon(e.state, 22), STATE[e.state]), el('p', {}, el('b', {}, e.where)), el('p', {}, e.text),
    el('p', { class: 'until' }, `${e.expired ? 'Venció' : 'Vale hasta'} ${dot(when(e.expires_at, board.now))} `, ...sources(e), `, ${ago(e.published_at, board.now)}.`),
    e.reach ? fold('far-' + e.event, 'people', 'A quién le queda lejos', far.places ? `${far.places === 1 ? 'Una localidad' : `${number(far.places)} localidades`}, ${people(far.people)}` : 'Localidades sin otro camino', ...farText(e.reach, e.expired).map(text => el('p', {}, text)), farRows(e.reach.towns),
      e.expired ? null : el('button', { type: 'button', class: 'see', onclick: () => look(e) }, icon('map', 18), 'Verlos en el mapa'), el('p', { class: 'soft' }, FAR_NOTE)) : null,
    e.history.length ? fold('before-' + e.event, 'clock', 'Antes de esto', e.history.length === 1 ? 'Un aviso anterior' : `${e.history.length} avisos anteriores`, el('ul', { class: 'plain' }, ...e.history.map(n => el('li', {}, `${when(n.published_at, board.now)}: ${n.text} `, link(n.url, 'Fuente'))))) : null)
}
function choice(w) {
  const extra = [w.toll_km && `${w.toll_km} km de cuota`, w.dirt_km && `${w.dirt_km} km de terracería`].filter(Boolean).join(', ')
  return el('button', { type: 'button', class: 'choice', 'aria-pressed': String(w === way), onclick: () => take(w) },
    el('span', {}, el('b', {}, w.name), el('small', {}, `${w.km} km${extra ? ', ' + extra : ''}`)), el('span', {}, el('b', {}, duration(w.minutes)), el('small', { class: w.state }, w.state === 'none' ? 'sin avisos' : STATE[w.state].toLowerCase())))
}
const skyIcon = (air, at) => { const level = strength(air.mm), dark = isDark(at); return level > 1 ? 'rain' : level ? 'drizzle' : /nublado|cubierto/i.test(air.sky) && !/medio/i.test(air.sky) ? 'cloud' : /medio|poco/i.test(air.sky) ? dark ? 'veiled' : 'partly' : dark ? 'moon' : 'sun' }
const tell = (key, text) => { const line = document.querySelector(`#fold-${key} > summary small`); if (line) swap(line, text) }
function towns(moment) {
  const box = $('towns')
  if (!box) return
  const rows = passing(way, moment), known = rows.filter(s => s.air), wet = known.filter(s => s.air.mm > 0)
  tell('towns', !known.length ? `${rows.length} pueblos, sin pronóstico` : wet.length ? `Lluvia en ${wet.length === rows.length ? 'los' : `${wet.length} de`} ${rows.length} pueblos` : `Sin lluvia en los ${rows.length} pueblos`)
  if (box.childElementCount !== rows.length) box.replaceChildren(...rows.map((s, i) => el('li', {}, el('button', { type: 'button', onclick: () => { visit(s.km) } }, el('time', {}), el('span', {}, el('b', {}, s.name), el('small', {}, `${number(Math.round(heightAt(way, s.km) / 10) * 10)} m${i ? `, km ${Math.round(s.km)}` : ''}`)), el('span', { class: 'air' })))))
  rows.forEach((s, i) => {
    const [time, , air] = box.children[i].firstChild.children
    time.textContent = hour(i === rows.length - 1 ? moment + way.minutes * 60 : s.at)
    const text = s.air ? s.air.mm > 0 ? `${s.air.mm.toFixed(1)} mm` : `${Math.round(s.air.temp)} °C` : 'sin dato', name = s.air ? skyIcon(s.air, s.at) : 'none'
    if (air.dataset.is !== name + text) { air.dataset.is = name + text; air.className = `air r${s.air ? strength(s.air.mm) : 0}`; air.replaceChildren(icon(name, 21), text); air.title = s.air ? RAIN[strength(s.air.mm)] : '' }
  })
}
/** 'una zona de derrumbe', '3 zonas de derrumbe y un punto inundable' */
const spots = found => ['slides', 'floods'].map(kind => [kind, found.reduce((sum, r) => sum + (r.kind === kind ? r.count : 0), 0)]).filter(([, n]) => n)
  .map(([kind, n]) => kind === 'slides' ? n === 1 ? 'una zona de derrumbe' : `${n} zonas de derrumbe` : n === 1 ? 'un punto inundable' : `${n} puntos inundables`).join(' y ')
/** The hills and the streams of the way that have rain at the hour you go by. It changes with the hour. */
function risky(moment) {
  const box = $('risky')
  if (!box) return
  const found = risks(way, moment), known = way.weather.departures.length > 0
  const all = spots([{ kind: 'slides', count: way.slides.length }, { kind: 'floods', count: way.floods.length }]), most = strength(Math.max(...found.map(r => r.mm)))
  const storm = stormy(moment), key = JSON.stringify([found, known, storm?.warning])
  if (box.dataset.key === key) return
  box.dataset.key = key
  tell('risky', found.length ? `${RAIN[most]} en ${spots(found)}` : capital(all))
  put(box, found.length ? [el('p', {}, el('b', {}, `${RAIN[most]} en ${spots(found)}`), ' a la hora en que pasas, según el SMN:'),
    ...found.map(r => el('button', { type: 'button', onclick: () => visit(r.km) }, icon(r.kind === 'slides' ? 'peak' : 'water', 20), el('span', {}, el('b', {}, r.near), el('small', {}, spots([r]))), el('span', { class: `air r${strength(r.mm)}` }, el('time', {}, hour(r.at)), `${r.mm.toFixed(1)} mm`)))]
    : el('p', {}, `Este camino tiene ${all}. ${known ? `A la hora en que pasas, el pronóstico por hora del SMN no marca ahí lluvia moderada ni fuerte. ${storm ? '' : 'Eso no descarta un derrumbe.'}` : 'El pronóstico no se pudo leer.'}`),
  storm ? el('p', { class: 'storm' }, el('b', {}, `Ese día el SMN avisa ${dot(storm.warning)}`), ' El pronóstico por hora puede quedarse corto.') : null)
}
/** Takes to a part of the sheet, and it nods so that the eye finds it. */
function reveal(id) {
  if (!wide.matches) tab.go(1); else if (solo()) widen()
  const node = $(id)
  if (node?.matches('details')) node.open = true
  if (node) { node.scrollIntoView({ block: 'start', behavior: calm.matches ? 'auto' : 'smooth' }); node.animate([{ scale: 1 }, { scale: 1.02 }, { scale: 1 }], { duration: 420 }) }
}
const open = event => reveal('notice-' + event.event)
/** A tap on a town takes the van there. */
function visit(km) { settle(); dragging = true; if (passage.shown) passage.map?.touch(); scene.goTo(km, .7); quiet(4200) }

// ---- Choosing

function take(next, { quick = false, stay = false } = {}) {
  if (riding) { riding.abort(); riding = null }
  way = next
  const picked = hours.show(way, board.now, chosen, storms().map(m => m.day))
  chosen = picked.at; leaving = picked.leaving
  const signs = eventsOf(way).map(event => ({ event, km: kmOfEvent(way, event) })).filter(s => s.km != null)
  labels.leave()
  const shut = signs.filter(s => s.event.status === 'closed').map(s => s.km)
  way.shut = shut.length ? Math.min(...shut) : null
  scene.setWay(way, { leaves: leaving, quick: quick || passage.shown, closures: shut })
  labels.show(way, signs); labels.hours(way, leaving); setTimeout(() => { if (!passage.shown) labels.enter() }, quick || calm.matches ? 0 : 520)
  header(); phrase(); fill(); controls()
  passage.way(now(), stay)
  document.title = `${startName(trip)} a ${trip.name}${way.state === 'none' ? '' : `: ${STATE[way.state].toLowerCase()}`} | Tramo`
}
let asked = 0, ahead = 0 // seconds between the clock of the server and the one of this phone
/** What was kept in the phone has the hour at which it was read, and the clock of the phone goes on. */
const onTime = fresh => {
  if (!fresh.saved) ahead = fresh.now - Date.now() / 1000
  Object.assign(fresh, { read: fresh.now, now: Date.now() / 1000 + ahead, ahead })
  return fresh
}
async function choose(id, { unasked, ...options } = {}) {
  const mine = ++asked, same = trip?.id === id ? way.name : null // with fresh data, who was looking at another way stays there
  document.body.classList.add('busy')
  try {
    const [fresh, elsewhere] = await Promise.all([api('/trips/' + id), startOf(id) === start ? null : from(startOf(id))])
    if (mine !== asked) return
    if (elsewhere) { ({ places, starts, start, board, rain } = elsewhere); if (board.saved) { grow(board); alone() } passage.map?.rained() }
    fresh.ways.forEach(prepare)
    trip = fresh; board.now = Date.now() / 1000 + ahead
    if (fresh.saved) grow(board, trip); else if (!board.saved) saved.seen(id, board.read)
    if (location.hash.slice(1).split('/')[0] !== id) history.replaceState(history.state, '', '#' + id + (passage.shown ? '/mapa' : ''))
    if (!unasked) store.write('recent', [id, ...store.read('recent', []).filter(x => x !== id)].slice(0, 8))
    take(trip.ways.find(w => w.name === same) ?? trip.ways[0], options)
    say(`${startName(trip)} a ${trip.name}. ${STATE[way.state]}.`)
  } catch (error) {
    if (!trip) throw error
    if (mine === asked) note(`${navigator.onLine ? 'No pudimos abrir' : 'Sin conexión: no pudimos abrir'} el viaje a ${starts.find(p => p.id === id.split('--').at(-1))?.name ?? 'ese lugar'}.`, navigator.onLine ? 'caution' : 'offline')
  } finally { if (mine === asked) document.body.classList.remove('busy') }
}
function controls() {
  hours.thread(el('button', { type: 'button', class: 'ride', 'aria-label': riding ? 'Detener el recorrido' : `Recorrer el viaje: ${way.km} km, ${duration(way.minutes)}`, onclick: ride }, icon(riding ? 'stop' : 'play', 16), duration(way.minutes)), `${way.km} km`)
}
async function ride() {
  if (riding) return riding.abort()
  const stop = way.shut ?? way.long
  if (calm.matches) { dragging = true; scene.putAt(stop); quiet(6000); return }
  const mine = riding = new AbortController()
  settle()
  document.body.classList.add('riding'); controls()
  let how
  if (passage.shown) how = await cross(stop, mine.signal)
  else {
    written()
    const { tour } = await import('./ride.js')
    how = await tour({ scene, stop, signal: mine.signal })
  }
  if (riding !== mine) return
  riding = null
  document.body.classList.remove('riding'); controls(); labels.choose(way); phrase()
  if (how === 'there') say(stop < way.long ? 'La carretera está cerrada en este punto.' : `Llegaste a ${trip.name}.`)
  dragging = true; quiet(1800)
}
/** On the map there is no slope to climb: the van follows the road and the sky changes with the hour. */
const cross = (stop, signal) => new Promise(done => {
  const from = scene.km > stop * .97 ? 0 : scene.km, end = animate(2500 + 7500 * (stop - from) / way.long, t => { if (!signal.aborted) { scene.putAt(from + (stop - from) * (t < .5 ? 2 * t * t : 1 - (2 - 2 * t) ** 2 / 2)); passage.map?.touch() } }, () => done('there'))
  signal.addEventListener('abort', () => { end(); done('left') })
})
const readAt = b => b.sources.forecast.read_at
let wanted = null
/** The towns that a closure leaves far, on the map. */
function look(event) {
  wanted = [event.point ?? event.lines[0][0], ...board.reach?.towns.map(t => t.point) ?? []]
  settle()
  passage.shown ? arrived() : passage.show(true)
}
function arrived() {
  if (wanted) passage.map?.look(wanted)
  else if (!wide.matches && !store.read('pulled', false)) { store.write('pulled', true); if (tab.level === REST) note('Jala la hoja y verás más mapa', 'down') }
  wanted = null
}
/** The rain of the whole state, for the map and for the list of places. */
const readRain = (of = start) => api('/rain' + leavingFrom(of)).then(r => { if (of !== start) return; rain = r; picker.update({ rain, start }); passage.map?.rained() }, () => {})
/** Everything that depends on where the trips start. */
async function from(id) {
  const [board, list, rain] = await Promise.all([api('/board' + leavingFrom(id)), api('/places' + leavingFrom(id)), api('/rain' + leavingFrom(id)).catch(() => null)])
  return { board: onTime(board), places: list.places, starts: list.starts, start: id, rain }
}
async function refresh() {
  if (!trip || board.replay || riding || hours.held) return
  try {
    const of = start, fresh = await api('/board' + leavingFrom(of))
    if (of !== start) return
    if (fresh.saved) return old()
    const news = b => JSON.stringify([b.events, b.reports, b.bulletins, readAt(b), Object.values(b.sources).map(s => s.late)]), same = news(fresh) === news(board)
    if (readAt(fresh) !== readAt(board)) readRain()
    if (same && fresh.sources.stations?.read_at !== board.sources.stations?.read_at) gauge()
    board = onTime(fresh); alone(false)
    if (same) { saved.seen(trip.id, board.read); hours.tick(fresh.now); readings() } else choose(trip.id, { quick: true, stay: true })
  } catch { old() } // and it tries again in a minute
}
/** The stations speak every quarter of an hour: only what they measure changes, and nothing moves. */
async function gauge() {
  const mine = trip, fresh = await api('/trips/' + trip.id).catch(() => null)
  if (!fresh || fresh.saved || trip !== mine) return
  for (const w of trip.ways) w.measured = fresh.ways.find(f => f.name === w.name)?.measured ?? []
  fill(); phrase()
}
/** Without a connection the hours go by all the same, and the notices expire. */
function old() {
  alone(); board.now = Date.now() / 1000 + ahead
  if (grow(board, trip)) take(way, { quick: true, stay: true }); else hours.tick(board.now)
}
setInterval(() => { if (!document.hidden) refresh() }, 30000)
/** A server that has just started takes a few seconds to read the forecast. */
function untilRain(tries = 12) { if (tries && !board.replay && !readAt(board)) setTimeout(() => refresh().then(() => untilRain(tries - 1)), 4000) }
addEventListener('offline', () => { if (board && !board.replay) alone() }); addEventListener('online', refresh)

// ---- Start

/** Whether there is a trip with that name: a destination, or two different places. */
function known(id) {
  const [a, b] = id.includes('--') ? id.split('--') : ['tuxtla', id], some = id => starts.some(p => p.id === id)
  return a !== b && some(a) && some(b) && !(id.includes('--') && a === 'tuxtla')
}
async function begin() {
  const wanted = location.hash.slice(1).split('/')[0], recent = store.read('recent', [])
  // An address can name a place that does not exist and, without a connection, only what was kept can be opened
  let failed
  for (const id of new Set([startOf(wanted || recent[0] || ''), ...saved.starts(), 'tuxtla'])) {
    const found = await Promise.all([api('/board' + leavingFrom(id)), api('/places' + leavingFrom(id))]).catch(error => { failed = error })
    if (found) { [board, { places, starts }] = found; start = id; break }
  }
  if (!board) throw failed
  onTime(board)
  if (board.saved) { grow(board); lost = true }
  const here = id => known(id) && (!lost || saved.at(id))
  const before = here(wanted) ? wanted : recent.find(here) ?? (lost ? saved.trips().find(known) : undefined), id = before ?? 'pichucalco'
  picker = createPicker({ dialog: $('picker'), wide, store, onpick: choose, onstart: from, onmap: () => passage.show(true, { all: true }) })
  const forecast = readRain()
  const whereTo = async () => { await Promise.race([forecast, new Promise(done => setTimeout(done, 350))]); picker.open({ board, rain, places, starts, start, at: chosen, current: before || store.read('recent', []).length ? trip.id : null }) }
  $('where').addEventListener('click', whereTo)
  const mapped = location.hash.endsWith('/mapa')
  await choose(id, { quick: true, unasked: !before })
  measure()
  if (mapped) passage.show(true, { quick: true, history: false })
  document.body.classList.remove('loading')
  idle(); untilRain()
  if (!before) { $('picker').addEventListener('close', () => setTimeout(hint, 900), { once: true }); return whereTo() } // the first question is where to
  if (!calm.matches && !mapped) enter()
  setTimeout(hint, 1600)
}
/** The first time, the bar moves a little and then the sheet does: one slides and the other one can be pulled. */
function hint() {
  if (store.read('hinted', false) || calm.matches) return
  hours.hint()
  if (!wide.matches && tab.level === REST && !passage.shown) setTimeout(() => $('sheet').animate([{ translate: '0 0' }, { translate: '0 -34px' }, { translate: '0 0' }], { duration: 900, easing: 'cubic-bezier(.45,0,.2,1)' }), 2300)
}
/** The first time everything arrives in order: the far mountains, the near one, the road and then the names. */
function enter() {
  scene.show.rise = scene.show.road = scene.show.rain = scene.show.car = 0
  scene.during(1500, t => {
    const ms = t * 1500
    scene.show.rise = clamp(ms / 900, 0, 1); scene.show.road = inOut(clamp((ms - 420) / 900, 0, 1)); scene.show.rain = smooth(800, 1400, ms); scene.show.car = smooth(380, 620, ms)
  })
}
addEventListener('hashchange', () => { const id = location.hash.slice(1).split('/')[0]; if (trip && id !== trip.id && known(id)) choose(id) })
begin().catch(error => {
  console.error(error)
  document.body.classList.remove('loading')
  $('say').replaceChildren(el('h2', {}, 'No pudimos leer los avisos'), el('p', {}, 'Revisa tu conexión y vuelve a intentar. Mientras tanto, consulta a Protección Civil.'))
})
globalThis.tramo = { scene, hours, tab, labels, passage, choose, get board() { return board } }
