// From the landscape to the map and back. It is the same road: the profile bends like a wire until it lies on the map.
import { dayWord, el, hour, icon, onDay, put, shape, shortHour } from './common.js'
import { bend, calm, clamp, fit, inOut, smooth } from './motion.js'
import { css, tones } from './sky.js'
import { corners, pointAt, strength, sunAt } from './way.js'
import { t } from './words.js'

const STEPS = 160, SECONDS = 1.15
const LAYERS = [
  ['rain', 'rain', t`Lluvia`, t`Pronóstico del SMN, por municipio y hora`],
  ['clouds', 'satellite', t`Nubes`, t`Fotos del satélite GOES-19`],
  ['risks', 'peak', t`Derrumbes e inundaciones`, t`Dónde ha pasado, y si hoy llueve ahí`],
  ['weak', 'no_way', t`Puntos delicados`, t`A cuánta gente deja lejos un cierre`],
]

export function createPassage({ scene, nodes, store, room, forecast, state, note, onchange, onplace, onway, onsign, onkm }) {
  const { stage, land, box, flip, tools, legend, window: frame } = nodes
  let map = null, loading = null, shown = false, landed = false, whole = false, part = 0, raf = 0, last = 0, wire = null, seen = 0, broken = false
  let on = { rain: true, risks: false, weak: false, ...store.read('layers', {}), clouds: false }, open = false, sky = null, told = false

  // ---- The button: a small window to the other view

  function face() {
    const { way, leaving } = state()
    if (!way) return
    const picture = shape('svg', { viewBox: '0 0 52 40', 'aria-hidden': 'true' })
    if (!shown) {
      const line = fit(Array.from({ length: 40 }, (_, i) => pointAt(way, way.long * i / 39)), 52, 40, { top: 8, bottom: 8, left: 10, right: 10 }).map(p => p.map(v => v.toFixed(1)).join(' ')).join('L')
      picture.append(shape('rect', { width: 52, height: 40, class: 'land-2' }), shape('path', { d: 'M0 30Q14 22 26 31T52 26V40H0Z', class: 'land-3' }), shape('path', { d: 'M52 6Q38 14 30 9T10 3L0 9V0H52Z', class: 'land-1' }), shape('path', { d: 'M' + line, fill: 'none', stroke: '#fff', 'stroke-width': 5.5, 'stroke-linejoin': 'round', 'stroke-linecap': 'round' }), shape('path', { d: 'M' + line, fill: 'none', stroke: '#ffb429', 'stroke-width': 3, 'stroke-linejoin': 'round', 'stroke-linecap': 'round' }))
    } else {
      const c = tones(sunAt(leaving + way.minutes * 30)), n = way.relief.length - 1, line = way.relief.map(([, z], i) => `${(i / n * 52).toFixed(1)} ${(35 - z / 3000 * 27).toFixed(1)}`).join('L')
      ;[[0, 12], [1, 9], [2, 9], [4, 10]].reduce((y, [row, tall]) => { picture.append(shape('rect', { y, width: 52, height: tall + 1, fill: css(c[row]) })); return y + tall }, 0)
      picture.append(shape('path', { d: `M0 40L${line}L52 40Z`, fill: css(c[9]) }), shape('path', { d: 'M' + line, fill: 'none', stroke: '#ffb429', 'stroke-width': 2.4, 'stroke-linejoin': 'round' }))
    }
    put(flip, picture, el('span', {}, shown ? t`Paisaje` : t`Mapa`))
    flip.setAttribute('aria-label', shown ? t`Ver el paisaje del viaje` : t`Ver el viaje en el mapa`)
  }

  // ---- The wire. `part` goes from 0, the landscape, to 1, the map, and can turn back at any moment.

  const road = () => { const { way } = state(); return Array.from({ length: STEPS + 1 }, (_, i) => pointAt(way, way.long * i / STEPS)) }
  function aim() {
    const { W, H } = scene.size, line = road()
    if (map && !shown) wire = bend(scene.points(STEPS), map.project(line), W, H)
    else if (map) { map.resize(); map.frame(whole, 0); wire = bend(scene.points(STEPS), map.project(line), W, H) }
    else wire = bend(scene.points(STEPS), fit(line, W, H, room(whole), corners(state().trip, whole)), W, H)
  }
  function tick(now) {
    raf = 0
    const dt = Math.min(.05, (now - last) / 1000); last = now
    part = clamp(part + (shown ? dt : -dt) / SECONDS, 0, 1)
    if (map && shown) seen = Math.min(1, seen + dt / .32) // the map arrives when it is ready, and then it stays under the wire
    paint()
    const done = shown ? part === 1 && seen === 1 : part === 0
    if (done) finish(); else raf = requestAnimationFrame(tick)
  }
  function paint() {
    const away = smooth(.08, .44, part)
    scene.show.land = 1 - smooth(.05, .27, part); scene.show.line = part > 0 ? wire(inOut(clamp((part - .12) / .76, 0, 1))) : null
    land.style.opacity = 1 - away; land.style.transform = away ? `translateY(${(26 * away).toFixed(1)}px)` : ''
    box.style.opacity = away; box.style.setProperty('--seen', seen.toFixed(3)); box.style.visibility = part > 0 ? 'visible' : 'hidden'
    document.body.style.setProperty('--part', smooth(0, .2, part).toFixed(3))
    scene.wake()
  }
  function finish() {
    landed = shown
    if (shown) { map.reveal(true); setTimeout(() => { if (landed) { scene.show.line = null; stage.style.visibility = 'hidden' } }, calm.matches ? 0 : 200) } // the wire leaves when the road is there
    else { scene.show.line = null; scene.show.land = 1; land.style.opacity = ''; land.style.transform = ''; map?.sleep() }
    document.body.classList.toggle('on-map', shown)
    onchange(shown, true)
  }
  const go = () => { if (!raf) { last = performance.now(); raf = requestAnimationFrame(tick) } }

  function load() {
    return loading ??= (async () => {
      const { createMap } = await import('./map.js')
      const fresh = await createMap({ box: nodes.tiles, places: () => state().places, room, forecast, onplace, onway, onsign, onkm, onlabel: words, ontip: tell })
      const { way, trip, board, leaving } = state()
      fresh.resize(); fresh.hour(leaving); fresh.show(way, trip, board); fresh.here(scene.here(), false); fresh.reveal(false); fresh.layers(on, cloudy); fresh.frame(whole, 0)
      await fresh.settled()
      map = fresh
      if (!shown) map.sleep()
      return fresh
    })().catch(error => { console.warn('map', error); loading = null; broken = true; throw error })
  }

  /** Without spending the data of a phone: on Wi-Fi, or on a computer, the map is made while nobody touches anything and then it opens at once. */
  function ahead() {
    const net = navigator.connection, free = net?.type ? /wifi|ethernet/.test(net.type) : !matchMedia('(pointer: coarse)').matches
    if (!loading && !broken && free && !net?.saveData) load().catch(() => {})
  }
  /** Making the map stops the page for some moments. Meanwhile the landscape comes closer, which the screen can do by itself. */
  function lean() {
    const near = stage.animate([{ scale: 1 }, { scale: 1.05 }], { duration: 1100, easing: 'cubic-bezier(.35,0,.25,1)', fill: 'forwards' })
    return () => { stage.animate([{ scale: getComputedStyle(stage).scale }, { scale: 1 }], { duration: 380, easing: 'ease-in-out' }); near.cancel() }
  }

  async function show(next, { all = false, quick = false, history: write = true } = {}) {
    if (next === shown) { if (next && all !== whole) { whole = all; map?.frame(whole); buttons() } return }
    whole = all; open = false
    if (!next) { map?.reveal(false); document.body.classList.remove('on-map') } // what is written over the map goes first
    if (next) map?.wake(state().leaving)
    if (!next || map) { const was = shown; shown = next; aim(); shown = was }
    else if (!wire || part === 0) { shown = true; aim() }
    shown = next; landed = false; broken = false
    stage.style.visibility = ''
    if (write) { const url = '#' + state().trip.id + (next ? '/mapa' : ''); next ? history.pushState({ map: true }, '', url) : history.state?.map ? history.back() : history.replaceState(null, '', url) }
    onchange(shown, false); face(); buttons()
    if (calm.matches || quick) {
      if (next) { try { await load() } catch { return fail() } }
      part = next ? 1 : 0; if (next) seen = 1; paint(); finish()
      return
    }
    if (next && !map) {
      const back = lean(), ready = load()
      ready.then(() => { words(map.label()) }, fail)
      await Promise.race([ready, new Promise(done => setTimeout(done, 1300))]).catch(() => {})
      back()
      if (!shown) return // it was turned back while it waited
    }
    go()
  }
  function fail() {
    if (!shown) return
    show(false)
    navigator.onLine ? note(t`El mapa no pudo abrir aquí`) : note(t`Sin conexión: el mapa no pudo abrir`, 'offline')
  }

  // ---- What is written over the map: which hour it shows, and the layers

  function words(now) {
    if (on.clouds || told || !now) return
    const { board, lost } = state(), shut = board.events.some(e => e.state === 'closed'), day = dayWord(now.at, board.now), time = shortHour(Math.round(now.at / 600) * 600), text = t`${onDay(day)} a las ${time}`.replace('las 1 ', 'la 1 ').replace('las 1:', 'la 1:'), key = text + (now.most == null ? '?' : now.most > 0) + on.rain + (on.risks && now.wet) + on.risks + on.weak + lost + shut
    if (legend.dataset.key === key) return
    legend.dataset.key = key; legend.className = 'legend'
    const old = [ // what else has a colour on the map, only while it is there
      // Two things are red: where it is closed, and who is farther because of it
      shut && el('span', { class: 'scale' }, el('i', { class: 'shut' }), t`Tramo cerrado`),
      shut && el('span', { class: 'scale' }, el('i', { class: 'far-dot' }), t`Quedan más lejos por el cierre`),
      on.risks && el('span', { class: 'scale' }, el('i', { class: 'slide-dot' }), t`Zona de derrumbe`, el('i', { class: 'flood-dot' }), t`Inundable`),
      on.risks && now.wet && el('span', { class: 'scale' }, el('i', { class: 'wet-dot' }), t`Con lluvia moderada o fuerte`),
      on.weak && el('span', { class: 'scale lines' }, ...[t`mil`, t`5 mil`, t`15 mil lejos`].flatMap((words, i) => [el('i', { class: 'w' + i }), words])),
      lost ? el('span', { class: 'lost' }, icon('offline', 15), t`Sin conexión, avisos de las ${hour(board.read)}`) : null]
    if (!on.rain) return put(legend, el('b', {}, text[0].toUpperCase() + text.slice(1)), old)
    const level = strength(now.most)
    put(legend, el('b', {}, t`Lluvia ${text}`), now.most ? el('span', { class: 'scale' }, el('i', { class: 'r1' }), t`ligera`, el('i', { class: 'r2' }), t`moderada`, level > 2 ? [el('i', { class: 'r3' }), t`fuerte`] : null) : el('span', {}, now.most == null ? t`El pronóstico no se pudo leer` : t`Nada en el pronóstico del estado`), old)
  }
  function cloudy(at, i, all) {
    sky = [at, i, all]
    if (told) return
    delete legend.dataset.key; legend.className = 'legend'
    put(legend, el('b', {}, at ? t`Nubes, ${hour(at)}` : t`La NASA no respondió`), el('span', {}, at ? t`Foto del satélite. No dice si el camino está abierto.` : t`Intenta en un minuto.`), at ? el('span', { class: 'frames' }, ...Array.from({ length: all }, (_, k) => el('i', { class: k === i ? 'on' : '' }))) : null)
  }
  /** What was touched on the map, in the place of the legend. Returns where the card is, so that it does not cover it. */
  function tell(...content) {
    const was = told
    told = Boolean(content[0])
    if (told) {
      delete legend.dataset.key; legend.className = 'legend told-card'
      put(legend, el('button', { type: 'button', class: 'x', 'aria-label': t`Cerrar`, onclick: () => map.tip(null) }, icon('close', 18)), ...content)
      if (!calm.matches) legend.animate([{ opacity: .3, transform: 'translateY(10px) scale(.97)' }, { opacity: 1, transform: 'none' }], { duration: 280, easing: 'cubic-bezier(.2,.9,.3,1)' })
      const card = legend.getBoundingClientRect(), all = frame.getBoundingClientRect()
      return { top: card.top - all.top, right: card.right - all.left }
    }
    if (was) { delete legend.dataset.key; on.clouds && sky ? cloudy(...sky) : words(map?.label()) }
  }
  function choose(key, value) {
    on = { ...on, [key]: value }
    if (value && key === 'clouds') on.rain = false // one is the sky of now and the other one is a forecast
    if (value && key === 'rain') on.clouds = false
    store.write('layers', on)
    delete legend.dataset.key
    map?.layers(on, cloudy)
    if (!on.clouds && map) words(map.label())
    buttons()
  }
  function buttons() {
    const menu = !open ? null : el('div', { class: 'menu', role: 'group', 'aria-label': t`Qué ver en el mapa` }, ...LAYERS.map(([key, name, title, text]) => el('button', { type: 'button', role: 'switch', 'aria-checked': String(on[key]), 'data-key': key, onclick: () => { choose(key, !on[key]); tools.querySelector(`[data-key=${key}]`)?.focus({ preventScroll: true }) } }, icon(name, 22), el('span', {}, el('b', {}, title), text), el('i', {}))))
    const fresh = open && !tools.querySelector('.menu')
    put(tools, menu,
      el('button', { type: 'button', class: 'round', 'aria-expanded': String(open), 'aria-label': t`Qué ver en el mapa`, onclick: () => { open = !open; buttons(); tools.querySelector(open ? '.menu button' : '.round')?.focus({ preventScroll: true }) } }, icon(open ? 'close' : 'layers', 22)),
      el('button', { type: 'button', class: 'round', 'aria-label': whole ? t`Ver solo tu viaje` : t`Ver todo Chiapas`, onclick: () => { whole = !whole; map?.frame(whole); buttons() } }, icon(whole ? 'sign' : 'frame', 22)),
      el('button', { type: 'button', class: 'round only-wide', 'aria-label': t`Acercar`, onclick: () => map?.zoom(1) }, icon('plus', 22)), el('button', { type: 'button', class: 'round only-wide', 'aria-label': t`Alejar`, onclick: () => map?.zoom(-1) }, icon('minus', 22)))
    if (fresh && !calm.matches) tools.querySelector('.menu').animate([{ opacity: 0, transform: 'translateY(12px) scale(.94)' }, { opacity: 1, transform: 'none' }], { duration: 260, easing: 'cubic-bezier(.2,.9,.3,1)' })
  }

  flip.addEventListener('click', () => show(!shown))
  new ResizeObserver(() => { box.style.setProperty('--legend', legend.offsetHeight + 'px') }).observe(legend)
  for (const type of ['pointerenter', 'pointerdown', 'focus']) flip.addEventListener(type, () => { import('./map.js').catch(() => {}) }, { once: true })
  addEventListener('popstate', () => {
    if (history.state?.picker || !state().trip) return
    const wanted = Boolean(history.state?.map)
    history.replaceState(history.state, '', '#' + state().trip.id + (wanted ? '/mapa' : '')) // the destination may have changed since then
    if (wanted !== shown) show(wanted, { history: false })
  })
  frame.addEventListener('pointerdown', () => map?.touch(), { passive: true })
  document.addEventListener('keydown', e => { if (e.key !== 'Escape' || !shown) return; if (open) { open = false; buttons(); tools.querySelector('.round').focus() } else if (told) map.tip(null) })

  return {
    show, face, ahead, words: () => { if (map) words(map.label()) },
    get shown() { return shown }, get landed() { return landed }, get map() { return map },
    /** Another way or another place while the map is open. */
    way({ way, trip, board, leaving }, stay) { if (!stay) whole = false; face(); buttons(); if (!map) return; map.hour(leaving); map.show(way, trip, board); if (shown && !stay) map.frame(false, 1200) },
    hour(at) { if (told) map.tip(null); map?.hour(at) },
    /** The sheet went up or down: the trip takes the room that is left, unless somebody moved the map. */
    fit() { if (map && shown && !map.mine) map.frame(whole, 520) },
    resize() { if (!map) return; map.resize(); if (shown && !map.mine) map.frame(whole, 0) },
    pause(value) { if (map && shown) map.pause(value) },
  }
}
