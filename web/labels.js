// What is written over the landscape: the towns, the signs of the notices and the card that goes with the van.
import { STATE, dot, el, hour, icon, number, shortHour } from './common.js'
import { calm, clamp } from './motion.js'
import { RAIN, beyond, passing, strength } from './way.js'
import { heard, t } from './words.js'

export function createLabels({ box, scene, onsign }) {
  let stops = [], signs = [], names = [], room = 0
  const card = el('div', { class: 'here', hidden: true }), summit = el('div', { class: 'summit off' }, icon('peak', 13), el('span', {}))
  let clear = 0 // down to where there are words over the sky

  /** Another way: every town gets its label, and then only the ones that fit are shown. */
  function show(way, events) {
    stops = way.stops.map((s, i) => {
      const end = i === 0 ? 'first' : i === way.stops.length - 1 ? 'last' : ''
      const time = el('small', {}), rain = el('small', { class: 'wet' })
      const node = el('div', { class: `stop ${end}`, style: `--n:${i}` }, el('i', {}), el('div', {}, el('b', {}, s.name), time, rain))
      return { node, time, rain, km: s.km, people: s.people, end, i, wide: 0, on: false }
    })
    signs = events.map(({ event, km }) => ({ km, node: el('button', { type: 'button', class: `sign ${event.state}`, 'aria-label': `${STATE[event.state]}: ${heard(event.where)}`, onclick: () => onsign(event) }, el('span', {}, icon(event.state, 20))) }))
    summit.lastChild.textContent = `${number(Math.round(way.top[1] / 10) * 10)} m`
    box.replaceChildren(...stops.map(s => s.node), summit, ...signs.map(s => s.node), card)
    for (const s of stops) { s.wide = s.node.lastChild.offsetWidth; s.tall = s.node.lastChild.offsetHeight + 17 } // with a line for the rain
    hours(way, null); choose(way)
  }
  /** The two ends always; then where it rains more, and the biggest towns, while they do not touch. */
  function choose(way) {
    const { W } = scene.size
    room = scene.cam.zx
    const kept = [], span = s => { const x = scene.xOf(s.km); return s.end === 'first' ? [x - 8, x + s.wide] : s.end === 'last' ? [x - s.wide, x + 8] : [x - s.wide / 2, x + s.wide / 2] }
    const order = [...stops].sort((a, b) => Boolean(b.end) - Boolean(a.end) || b.level - a.level || b.people - a.people)
    for (const s of order) { const [a, b] = span(s); if (s.end || room > 1.3 || a > 4 && b < W - 4 && kept.every(([c, d]) => b < c - 14 || a > d + 14)) { if (room > 1.3 && !s.end && !kept.every(([c, d]) => b < c - 14 || a > d + 14)) { s.on = false; continue } kept.push([a, b]); s.on = true } else s.on = false }
    for (const s of stops) s.node.classList.toggle('off', !s.on)
    names = stops.filter(s => s.on)
    move(way)
  }
  /** The hour you go by each town, and the rain at that hour. */
  function hours(way, leaving) {
    if (leaving == null) { stops.forEach(s => { s.level = 0 }); return }
    let changed = false
    passing(way, leaving).forEach((p, i) => {
      const s = stops[i], level = p.air ? strength(p.air.mm) : 0
      s.time.textContent = beyond(way, p.km) ? '' : hour(s.end === 'last' ? leaving + way.minutes * 60 : p.at)
      s.rain.textContent = level ? RAIN[level] : ''
      if (level !== s.level) { s.level = level; changed = true; if (level) s.wide = Math.max(s.wide, s.node.lastChild.offsetWidth) }
    })
    if (changed) choose(way)
  }
  function move(way) {
    if (!way) return
    for (const s of names) {
      const x = scene.xOf(s.km), y = scene.yOf(s.km)
      let low = y // the road must not cross the name
      const from = s.end === 'first' ? 0 : s.end === 'last' ? -s.wide : -s.wide / 2, to = from + s.wide
      for (let d = from; d <= to; d += 6) { const at = x + d; if (at >= scene.xOf(0) && at <= scene.xOf(way.long)) low = Math.max(low, scene.floor(at)) }
      const dip = Math.min(Math.max(24, scene.size.bottom - y - s.tall - 16), low - y)
      s.node.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`; s.node.style.setProperty('--dip', `${dip.toFixed(1)}px`)
      s.node.classList.toggle('hung', dip > 26) // far from its point: a line joins them
    }
    for (const s of signs) s.node.style.transform = `translate(${scene.xOf(s.km).toFixed(1)}px, ${scene.yOf(s.km).toFixed(1)}px)`
    top(way)
    if (room && Math.abs(scene.cam.zx - room) > .25) choose(way)
  }
  /** The height of the highest point, where there is sky for it: not behind the words, the van or a sign. */
  function top(way) {
    const x = scene.xOf(way.top[0]), y = scene.floor(x) - 13, { W } = scene.size, van = scene.xOf(scene.km)
    const free = y - 22 > clear && x > 40 && x < W - 40 && signs.every(s => Math.abs(scene.xOf(s.km) - x) > 62) && Math.abs(van - x) > 62
    summit.classList.toggle('off', !free); summit.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`
  }
  /** The card of the van: only while someone moves it. */
  function here(at, on) {
    if (!on) { if (!card.hidden && !card.dataset.leaving) { card.dataset.leaving = 1; const end = () => { if (card.dataset.leaving) { card.hidden = true; delete card.dataset.leaving } }; calm.matches ? end() : card.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 220, fill: 'none' }).finished.then(end, end) } return }
    delete card.dataset.leaving
    const { W } = scene.size, level = at.air ? strength(at.air.mm) : 0
    if (card.hidden) { card.hidden = false; card.replaceChildren(el('b', {}), el('span', {}), el('span', {})); if (!calm.matches) card.animate([{ opacity: 0, scale: .9 }, { opacity: 1, scale: 1 }], { duration: 220, easing: 'cubic-bezier(.2,.9,.3,1)' }) }
    const [a, b, c] = card.children
    a.textContent = at.close ? at.stop.name : t`Cerca de ${at.stop.name}`
    b.textContent = t`${number(Math.round(at.height / 10) * 10)} m de altitud, km ${Math.round(at.km)}`
    const time = shortHour(Math.round(at.at / 300) * 300)
    c.textContent = at.air ? t`Pasas ${dot(time)} ${RAIN[level]}` : t`Pasas ${time}`
    const wide = card.offsetWidth || 170
    card.style.transform = `translate(${clamp(at.x - wide / 2, 10, W - wide - 10).toFixed(1)}px, ${Math.max(70, at.y - at.tall).toFixed(1)}px) translateY(-100%)`
  }
  return { show, hours, move, choose, here, under(y) { if (Math.abs(y - clear) > 1) { clear = y; if (scene.way) top(scene.way) } }, enter() { box.classList.remove('out'); if (!calm.matches) stops.forEach(s => s.on && s.node.lastChild.animate([{ opacity: 0, transform: 'translateY(8px)' }, { opacity: 1, transform: 'none' }], { duration: 380, delay: s.i / stops.length * 420, easing: 'cubic-bezier(.2,.8,.2,1)', fill: 'backwards' })) }, leave() { box.classList.add('out') } }
}
