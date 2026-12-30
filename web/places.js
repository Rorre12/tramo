// Where to: the notices first, then your trips, and all the destinations by region or by name.
import { STATE, stateOf, ago, dayWord, duration, el, icon, inside, put, shape, shortHour, startOf, wayBack } from './common.js'
import { calm, sheet } from './motion.js'
import { find, prepare } from './search.js'
import { speakButton } from './settings.js'
import { css, tones } from './sky.js'
import { RAIN, strength, sunAt } from './way.js'
import { heard, t } from './words.js'

/** "El otro tarda 25 min más". The usual way is not always the fastest one. */
function otherWay(detour) {
  if (!detour) return t`No conocemos otro camino`
  const gap = Math.abs(detour.more_minutes), time = gap < 5 ? t`casi lo mismo` : detour.more_minutes < 0 ? t`${duration(gap)} menos` : t`${duration(gap)} más`
  return t`El otro tarda ${time}` + (!['none', 'open'].includes(detour.state) ? t`, también con aviso` : detour.dirt_km >= 1 ? t`, con terracería` : '')
}

const OUT = t`Playas, cascadas y ruinas`
const byName = (a, b) => a.name.localeCompare(b.name, 'es')

/** `onstart` gives what there is from another place: { places, starts, start, board, rain }. Nothing changes outside until a trip is chosen. */
export function createPicker({ dialog, wide, store, onpick, onmap, onstart }) {
  let places = [], all = [], by = new Map(), regions = [], starts = [], start = null, asking = false
  let board = null, rain = null, at = 0, current = null, shownAll = false
  const input = el('input', { type: 'search', autocomplete: 'off', autocapitalize: 'words', spellcheck: 'false', enterkeyhint: 'go' })
  const list = el('div', { class: 'list' }), found = el('p', { class: 'sr', role: 'status' })
  const title = el('h2', { id: 'picker-title', tabindex: -1 }), depart = el('div', { class: 'depart' })
  put(dialog, el('div', { class: 'handle', 'aria-hidden': 'true' }), el('div', { class: 'head' }, el('div', {}, title, speakButton(store, () => close()), el('button', { type: 'button', class: 'x', 'aria-label': t`Cerrar`, onclick: () => close() }, icon('close', 22))), depart,
    el('label', { class: 'search' }, icon('search', 20), input), found), list)

  /** Whose destinations these are. */
  function from(fresh) {
    ({ places, starts, board, rain } = fresh); start = starts.find(p => p.id === fresh.start); asking = false
    all = prepare(places); by = new Map(places.map(p => [p.id, p])); regions = [...new Set(places.map(p => p.region))].sort((a, b) => a.localeCompare(b, 'es'))
  }

  // ---- Where the trip starts: Tuxtla, unless somebody says something else

  function face() {
    title.textContent = asking ? t`¿De dónde sales?` : t`¿A dónde vas?`
    input.placeholder = asking ? t`Busca tu punto de salida` : t`Busca entre ${places.length} destinos`
    input.setAttribute('aria-label', asking ? t`Buscar punto de salida` : t`Buscar destino`)
    put(depart, ...asking ? [el('button', { type: 'button', class: 'pill', onclick: () => turn(false) }, icon('left', 18), t`Volver a los destinos`)] : [
      el('button', { type: 'button', class: 'pill', 'aria-label': t`Sales de ${start.name}. Cambiar el punto de salida`, onclick: () => turn(true) }, icon('start', 18), el('span', {}, t`Desde` + ' ', el('b', {}, start.name)), icon('down', 18)),
      current && startOf(current) === start.id ? el('button', { type: 'button', class: 'pill', onclick: () => pick(wayBack(current)) }, icon('turn', 18), t`Ver el regreso`) : null])
  }
  function turn(value) {
    asking = value; input.value = ''; found.textContent = ''; face(); full(); list.scrollTop = 0
    if (wide.matches) input.focus(); else title.focus({ preventScroll: true })
  }
  async function leave(id) {
    if (id === start.id) return turn(false)
    list.classList.add('busy')
    try {
      const fresh = await onstart(id)
      if (!asking) return // the window was closed, or somebody went back
      from(fresh); store.write('starts', [id, ...store.read('starts', []).filter(x => x !== id)].slice(0, 3)); turn(false)
    } catch { found.textContent = ''; list.prepend(el('p', { class: 'soft', role: 'alert' }, t`No pudimos cambiar el punto de salida. Revisa tu conexión.`)) } finally { list.classList.remove('busy') }
  }
  const origins = some => el('ul', {}, ...some.map(p => el('li', {}, el('button', { type: 'button', class: 'place origin', 'aria-current': p === start ? 'true' : null, onclick: () => leave(p.id) }, icon('start', 20), el('span', {}, el('b', {}, p.name), el('small', {}, p.region))))))
  function fromWhere() {
    const used = [...new Set(['tuxtla', start.id, ...store.read('starts', [])])].map(id => starts.find(p => p.id === id)).filter(Boolean)
    const big = [...starts].filter(p => !used.includes(p)).sort((a, b) => b.people - a.people).slice(0, 6)
    put(list, group(t`Tus puntos de salida`, origins(used)), group(t`Los más grandes`, origins(big)), group(t`Todos`, origins([...starts].sort(byName))))
  }

  // ---- One destination: a small window with its mountain, under the sky of the hour you would be on the way

  const rainOf = id => { const r = rain?.places[id], i = Math.round((at - rain?.from) / 3600); return r && r.rain_mm[i] != null ? strength(r.rain_mm[i]) : null }
  function view(p, level) {
    const c = tones(sunAt(at + p.minutes * 30)), top = z => 40 - 4 - z / 3000 * 27, n = p.relief.length - 1
    const line = p.relief.map((z, i) => `${(i / n * 60).toFixed(1)} ${top(z).toFixed(1)}`).join('L')
    return shape('svg', { viewBox: '0 0 60 40', class: 'view', 'aria-hidden': 'true', style: `background:linear-gradient(${css(c[0])}, ${css(c[2])} 60%, ${css(c[4])})` },
      shape('path', { d: `M0 40L${line}L60 40Z`, fill: css(c[9]) }), shape('path', { d: `M${line}`, fill: 'none', stroke: '#ffb429', 'stroke-width': 2, 'stroke-linejoin': 'round' }),
      ...Array.from({ length: (level || 0) * 4 }, (_, i) => { const x = (i * 37 + 9) % 60, y = (i * 23 + 4) % 28; return shape('path', { d: `M${x} ${y}l-1.6 6`, stroke: '#fff', 'stroke-width': 1.1, 'stroke-linecap': 'round', opacity: .85 }) }))
  }
  function row(p, { extra } = {}) {
    const level = rainOf(p.id), mark = board.trips[p.id], event = mark && board.events.find(e => mark.events.includes(e.event) && e.state === mark.state)
    const text = !mark ? level ? t`${RAIN[level]} en el camino` : level === 0 ? t`Sin avisos ni lluvia` : t`Sin avisos`
      : mark.state === 'closed' ? `${STATE.closed}. ${otherWay(mark.detour)}` : mark.state === 'open' ? `${STATE.open}, ${ago(event.published_at, board.now)}` : event ? stateOf(event) : STATE[mark.state]
    const name = !mark ? level ? 'drizzle' : null : mark.state === 'closed' ? mark.detour ? 'sign' : 'no_way' : mark.state
    return el('li', {}, el('button', { type: 'button', class: 'place', 'aria-current': p.id === current ? 'true' : null, onclick: () => pick(p.id) }, view(p, level),
      el('span', {}, el('b', {}, p.name), el('small', { class: mark?.state ?? `rain-${level || 0}` }, name && icon(name, 15), text)), el('span', { class: 'far' }, duration(p.minutes), el('small', {}, `${p.km} km`))), extra)
  }
  const rows = (some, options) => el('ul', {}, ...some.map(p => row(p, options)))

  // ---- The whole list

  const group = (name, ...content) => el('section', {}, typeof name === 'string' ? el('h3', {}, name) : name, ...content)
  function notices() {
    const events = [...board.events].sort((a, b) => ['closed', 'one_lane', 'unconfirmed', 'caution', 'open'].indexOf(a.state) - ['closed', 'one_lane', 'unconfirmed', 'caution', 'open'].indexOf(b.state) || b.published_at - a.published_at)
    if (!events.length) return null
    // The closures are never hidden behind a button
    const least = Math.max(3, events.filter(e => e.state === 'closed').length), some = shownAll ? events : events.slice(0, least)
    return group(t`Avisos ahora`, ...some.map(e => {
      const trips = e.trips.map(id => by.get(id)).filter(Boolean).sort((a, b) => b.people - a.people)
      return el('details', { class: `event ${e.state}`, open: events.length === 1 }, el('summary', {}, el('span', { class: 'badge' }, icon(e.state, 20)), el('span', {}, el('b', {}, stateOf(e)), el('small', {}, `${heard(e.where)}. ${trips.length === 1 ? t`Afecta el viaje a ${trips[0].name}` : trips.length ? t`Afecta ${trips.length} viajes` : t`No toca los viajes desde ${start.name}`}`)), icon('down', 20)), rows(trips.slice(0, 12)), trips.length > 12 ? el('p', { class: 'soft' }, t`Y ${trips.length - 12} más. Búscalos por nombre.`) : null)
    }), events.length > some.length ? el('button', { type: 'button', class: 'more', onclick: () => { shownAll = true; full() } }, t`Ver los ${events.length} avisos`) : null)
  }
  function mine() {
    const pinned = store.read('pinned', []).filter(id => by.has(id)), recent = store.read('recent', []).filter(id => by.has(id) && !pinned.includes(id)).slice(0, 4), ids = [...pinned, ...recent]
    if (!ids.length) return group(t`Los más grandes`, rows([...places].sort((a, b) => b.people - a.people).slice(0, 5))) // the first visit
    const keep = id => { const on = pinned.includes(id); return el('button', { type: 'button', class: 'keep', 'aria-pressed': String(on), 'aria-label': on ? t`Quitar ${by.get(id).name} de fijos` : t`Fijar ${by.get(id).name}`, onclick: () => { store.write('pinned', on ? pinned.filter(x => x !== id) : [...pinned, id]); full(); list.querySelector(`[data-keep="${id}"]`)?.focus() }, 'data-keep': id }, icon('keep', 20)) }
    return group(el('h3', {}, t`Tus viajes`, recent.length ? el('button', { type: 'button', class: 'more', onclick: () => { store.write('recent', []); full() } }, t`Borrar recientes`) : null), el('ul', {}, ...ids.map(id => row(by.get(id), { extra: keep(id) }))))
  }
  /** The biggest towns of a region that fit in one line. */
  const few = some => { const names = []; for (const { name } of some) if (names.length < 3 && [...names, name].join(', ').length < 29) names.push(name); const rest = some.length - names.length; return names.join(', ') + (rest ? t` y ${rest} más` : '') }
  function full() {
    if (asking) return fromWhere()
    const y = list.scrollTop
    put(list, notices(), mine(),
      group(t`Todos los destinos`, ...[OUT, ...regions].map(name => {
        const some = places.filter(p => name === OUT ? p.kind && p.kind !== 'town' : p.region === name).sort((a, b) => b.people - a.people), marked = some.filter(p => board.trips[p.id]), closed = marked.filter(p => board.trips[p.id].state === 'closed').length
        const box = el('details', { class: 'region', ontoggle: e => { if (e.target.open && e.target.childElementCount === 1) e.target.append(rows([...some].sort((a, b) => a.name.localeCompare(b.name, 'es')))) } }, el('summary', {}, el('span', {}, el('b', {}, name), el('small', {}, few(some))),
          marked.length ? el('span', { class: `count ${closed ? 'closed' : ''}` }, icon(closed ? 'closed' : 'one_lane', 15), `${marked.length}`) : null, icon('down', 20)))
        return box
      })),
      el('button', { type: 'button', class: 'whole', onclick: () => close().then(onmap) }, icon('map', 22), el('span', {}, el('b', {}, t`Ver todo Chiapas en el mapa`), t`Los avisos y la lluvia de todo el estado`)),
      el('p', { class: 'soft' }, t`La lluvia es la de salir ${inside(dayWord(at, board.now))} a las ${shortHour(at)}, según el SMN.`))
    list.scrollTop = y
  }
  function search() {
    const text = input.value.trim()
    if (!text) { found.textContent = ''; return full() }
    const some = find(asking ? prepare(starts) : all, text), sure = some[0]?.points >= 50
    found.textContent = some.length === 1 ? t`1 resultado` : some.length ? t`${some.length} resultados` : t`Sin resultados`
    put(list, some.length ? group(sure ? null : t`¿Quisiste decir…?`, asking ? origins(some.map(r => starts.find(p => p.id === r.place.id))) : rows(some.map(r => r.place))) : el('div', { class: 'empty' }, icon('search', 26), el('b', {}, t`No encontramos “${text}”`), el('p', {}, t`Tramo conoce las cabeceras de los municipios y los lugares más visitados. Prueba con el municipio al que pertenece tu pueblo.`)))
    list.scrollTop = 0
    if (!calm.matches) list.querySelectorAll('li').forEach((n, i) => n.animate([{ opacity: 0, transform: 'translateY(8px)' }, { opacity: 1, transform: 'none' }], { duration: 240, delay: i * 28, easing: 'cubic-bezier(.2,.8,.2,1)', fill: 'backwards' }))
  }
  input.addEventListener('input', search)
  input.addEventListener('keydown', e => { if (e.key === 'Enter') { const [first] = find(asking ? prepare(starts) : all, input.value); if (first) asking ? leave(first.place.id) : pick(first.place.id) } })

  // ---- It opens and closes like the sheet of the trip: it can be pulled down

  let closing = null
  const pull = sheet({ el: dialog, body: list, stops: () => [0, innerHeight], onlevel: i => { if (i && dialog.open && !closing) close() },
    onmove: y => dialog.style.setProperty('--shade', Math.max(0, 1 - y / innerHeight).toFixed(3)) })
  function open(state) {
    from(state); ({ at, current } = state)
    input.value = ''; shownAll = false; face(); full(); found.textContent = ''
    pull.resize(wide.matches); dialog.showModal(); list.scrollTop = 0
    history.pushState({ picker: true }, '')
    if (wide.matches) input.focus(); else { title.focus({ preventScroll: true }); pull.go(0) }
    if (!calm.matches) [...list.children].forEach((n, i) => n.animate([{ opacity: 0, transform: 'translateY(16px)' }, { opacity: 1, transform: 'none' }], { duration: 380, delay: 60 + i * 55, easing: 'cubic-bezier(.2,.8,.2,1)', fill: 'backwards' }))
  }
  function close(fromHistory = false) {
    if (!dialog.open) return Promise.resolve()
    if (closing) return closing
    let done
    closing = new Promise(end => { done = end }) // before anything moves: the sheet tells its level at once, and that also closes
    ;(async () => {
      const gone = fromHistory ? null : new Promise(end => addEventListener('popstate', end, { once: true }))
      if (!fromHistory) history.back()
      if (!wide.matches) await pull.go(1); else if (!calm.matches) await dialog.animate([{ opacity: 1, transform: 'none' }, { opacity: 0, transform: 'translateY(-8px) scale(.98)' }], { duration: 160, easing: 'ease-in' }).finished
      dialog.close(); await gone; closing = null; done()
    })()
    return closing
  }
  dialog.addEventListener('cancel', e => { e.preventDefault(); close() })
  dialog.addEventListener('close', () => { if (!closing && history.state?.picker) history.back() }) // some phones close it without asking
  dialog.addEventListener('click', e => { if (e.target === dialog) { const r = dialog.getBoundingClientRect(); if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) close() } })
  addEventListener('popstate', () => { if (dialog.open && !closing) close(true) })
  const pick = id => close().then(() => onpick(id))
  return { open, close, update(state) { if (dialog.open && state.start === start.id && !asking) { ({ board, rain } = { board, rain, ...state }); if (!input.value) full() } } }
}
