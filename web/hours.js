// The bar of hours: the day as a strip of sky, the rain of each departure and the clock that rolls under the finger.
import { dateOf, dayWord, dot, el, hour, icon, midnight, shortHour } from './common.js'
import { buzz, calm, clamp, mix, scrubber, smooth, spring } from './motion.js'
import { css, tones } from './sky.js'
import { RAIN, isDark, strength, sunAt } from './way.js'
import { t } from './words.js'

const HOUR = 3600
const HOURS = 24
const skyOf = at => { const c = tones(sunAt(at)); return `linear-gradient(${css(c[0])}, ${css(c[2])} 62%, ${css(c[3])})` }

/** One hand of the clock: the numbers roll and always stop at one. */
function drum() {
  const strip = el('span', { class: 'strip' }, ...[12, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12].map(n => el('i', {}, String(n))))
  const minutes = el('span', { class: 'minutes' }), half = el('small', {}), node = el('span', { class: 'drum' }, el('span', { class: 'hands' }, strip), minutes, half)
  const wide = h => { const n = (h % 12 + 12) % 12, two = k => k % 12 === 0 || k % 12 > 9 ? 1 : 0, i = Math.floor(n); return 1 + mix(two(i), two(i + 1), n - i) }
  let said = ''
  return {
    node,
    /** seconds of the moment; the minutes are the ones of the moment where it will rest. */
    set(at, rest) {
      const local = (at - 21600) / HOUR % 24, still = Math.round(((rest - 21600) / 60)) % 60
      const exact = local - still / 60, whole = Math.round(exact), off = exact - whole
      const h = whole + Math.sign(off) * smooth(.28, .5, Math.abs(off)) / 2 // a finger that rests between two hours reads one of them
      strip.style.transform = `translateY(${-((h % 12 + 12) % 12) / 13 * 100}%)`
      node.style.setProperty('--digits', wide(h).toFixed(3))
      const text = `:${String(still).padStart(2, '0')}|${((Math.round(h) % 24) + 24) % 24 < 12 ? 'a.m.' : 'p.m.'}`
      if (text !== said) { said = text; [minutes.textContent, half.textContent] = text.split('|') }
    },
  }
}

/**
 * onmove(seconds) runs with every frame of the finger, onhour(seconds) when it goes by a new hour and
 * onrest(seconds) when it is let go.
 */
export function createHours({ box, onmove, onhour, onrest }) {
  let way = null, now = 0, day = 0, first = 0, options = new Map(), held = 0, lately = 0
  const leave = drum(), arrive = drum()
  const marks = Array.from({ length: HOURS }, () => el('i', {}, el('u', {})))
  const input = el('input', { type: 'range', min: 0, max: HOURS - 1, step: 1, value: 8, 'aria-label': t`Hora de salida` })
  const thumb = el('span', { class: 'thumb' }, icon('left', 14), icon('right', 14)), bubble = el('span', { class: 'bubble' }, el('b', {}), el('span', {}))
  const best = el('span', { class: 'best' }, icon('sun', 15))
  const strip = el('div', { class: 'strip-sky' }, ...marks), bar = el('div', { class: 'bar' }, strip, best, thumb, bubble, input)
  const axis = el('div', { class: 'axis', 'aria-hidden': 'true' }, ...['12 a.m.', '6 a.m.', '12 p.m.', '6 p.m.'].map((t, i) => el('span', { style: `left:${(i * 6 + .5) / HOURS * 100}%` }, t)))
  const days = el('div', { class: 'days', role: 'group', 'aria-label': t`Día` })
  const earlier = el('button', { type: 'button', 'aria-label': t`Una hora antes`, onclick: () => step(-1) }, icon('left', 20)), later = el('button', { type: 'button', 'aria-label': t`Una hora después`, onclick: () => step(1) }, icon('right', 20))
  const thread = el('span', { class: 'thread' })
  // Nobody arrives by a road that is closed
  const end = el('div', { 'aria-hidden': 'true' }, el('em', {}, t`Llegas`), arrive.node, el('b', { class: 'no' }, t`No hay paso`)), shut = () => way.state === 'closed'
  box.replaceChildren(
    el('div', { class: 'clock' }, el('div', { 'aria-hidden': 'true' }, el('em', {}, t`Sales`), leave.node), thread, end),
    bar, axis, el('div', { class: 'under' }, days, el('div', { class: 'steps' }, earlier, later)))

  const start = i => day + i * HOUR
  const leaving = h => Math.max(start(h), now)
  const trip = at => options.get(at)
  const spoken = i => { const o = trip(start(i)); return shut() ? t`${dayWord(start(i), now)}, sales ${dot(hour(leaving(i)))} Este camino está cerrado.` : t`${dayWord(start(i), now)}, sales ${hour(leaving(i))} y llegas ${dot(hour(leaving(i) + way.minutes * 60))} ${rainWords(o)}` }

  let size = 0
  new ResizeObserver(() => { size = bar.clientWidth; draw(at.hour) }).observe(bar)
  const grow = spring(0, v => { held = v; draw(at.hour) }, { near: .004, slow: .02 })
  function draw(h) {
    if (!way) return
    const x = (h + .5) / HOURS * size
    thumb.style.transform = `translateX(${x.toFixed(1)}px) scale(${(1 + .1 * held).toFixed(3)})`
    bubble.style.transform = `translateX(${clamp(x, 66, size - 66).toFixed(1)}px) scale(${(.7 + .3 * held).toFixed(3)})`
    bubble.style.opacity = clamp(held * 1.6 - .2, 0, 1)
    marks.forEach((m, i) => { m.style.transform = `scaleY(${(1 + (.1 + .3 * held) * Math.exp(-((i - h) ** 2) / 11)).toFixed(3)})` })
    const out = leaving(h), rest = leaving(Math.round(h))
    leave.set(out, rest); arrive.set(out + way.minutes * 60, rest + way.minutes * 60)
  }
  function words(i) {
    const o = trip(start(i)), level = o ? strength(o.rain_mm) : 0
    bubble.firstChild.textContent = shortHour(leaving(i)); bubble.lastChild.textContent = o ? RAIN[level] : t`Sin pronóstico`
    bubble.dataset.level = level
    marks.forEach((m, k) => m.classList.toggle('on', k === i))
  }
  const at = scrubber({
    bar, input, count: () => HOURS, least: () => first,
    paint(h) { if (!way) return; draw(h); onmove(leaving(h)) },
    tick(i) { if (!way) return; buzz(); words(i); onhour(start(i), leaving(i)) },
    commit(i) { input.setAttribute('aria-valuetext', spoken(i)); onrest(start(i), leaving(i)) },
    onhold(on) { box.classList.toggle('held', on); grow.go(on ? 1 : 0, { response: .28, damping: .8 }); if (on) lately = performance.now() },
  })

  /** Another day or another trip: the strip changes, the hour stays if it can. */
  function fill(h) {
    first = Math.max(0, Math.floor((now - day) / HOUR))
    const some = marks.map((m, i) => {
      const o = trip(start(i)), level = o ? strength(o.rain_mm) : 0
      m.style.setProperty('--sky', skyOf(start(i) + HOUR / 2))
      m.className = i < first ? 'gone' : o ? '' : 'blind'
      m.dataset.level = level
      m.firstChild.style.setProperty('--r', o && o.rain_mm > 0 && i >= first ? (.2 + .62 * Math.sqrt(Math.min(1, o.rain_mm / 10))).toFixed(3) : 0)
      return i >= first && level
    })
    box.classList.toggle('dry', !some.some(Boolean))
    const good = way.weather.days.map(d => d.best).find(o => o && midnight(o.at) === day)
    best.hidden = !good || good.at < start(first)
    if (good) best.style.left = `${((good.at - day) / HOUR + .5) / HOURS * 100}%`
    at.jump(clamp(h, first, HOURS - 1)); input.min = first
    words(Math.round(at.hour)); input.setAttribute('aria-valuetext', spoken(Math.round(at.hour)))
    for (const button of days.children) button.setAttribute('aria-pressed', String(+button.dataset.day === day))
    earlier.disabled = start(Math.round(at.hour)) <= start(first) && day <= midnight(now)
  }
  function step(by) {
    const i = Math.round(at.hour) + by
    if (i < first && day > midnight(now)) { day -= 86400; fill(HOURS - 1) } else if (i >= HOURS) { if (day + 86400 < midnight(now) + 3 * 86400) { day += 86400; fill(0) } else return } else if (i >= first) return at.go(i, .3)
    const n = Math.round(at.hour); onhour(start(n), leaving(n)); onrest(start(n), leaving(n))
  }
  function rainWords(o) { return !o ? t`Sin pronóstico para esa hora.` : o.worst ? t`${RAIN[strength(o.rain_mm)]} en ${o.worst}.` : t`Sin lluvia pronosticada en el camino.` }

  return {
    /** wanted: the departure hour (seconds) that was chosen, or null to choose one. warned: the days with a notice of strong rain. */
    show(next, moment, wanted, warned = []) {
      way = next; now = Math.floor(moment / 60) * 60; options = new Map(way.weather.departures.map(o => [o.at, o]))
      end.classList.toggle('shut', shut())
      const today = midnight(now)
      if (wanted == null) { // the next hour with light, because the first question is not about the night
        const light = way.weather.departures.find(o => !isDark(Math.max(o.at, now)))
        wanted = light?.at ?? now - now % HOUR
      }
      day = clamp(midnight(wanted), today, today + 2 * 86400)
      days.replaceChildren(...[0, 1, 2].map(i => today + i * 86400).map(d => el('button', { type: 'button', 'data-day': d, 'aria-pressed': 'false',
        onclick: () => { if (d === day) return; day = d; fill(at.hour); const n = Math.round(at.hour); onhour(start(n), leaving(n)); onrest(start(n), leaving(n)) } }, dayWord(d, now), warned.includes(dateOf(d)) && [icon('front', 15), el('span', { class: 'sr' }, t`, con aviso de lluvias del SMN`)])))
      fill((wanted - day) / HOUR)
      size = bar.clientWidth; draw(at.hour)
      const n = Math.round(at.hour)
      return { at: start(n), leaving: leaving(n) }
    },
    thread: (...content) => thread.replaceChildren(...content),
    go(seconds) { if (midnight(seconds) !== day) { day = midnight(seconds); fill((seconds - day) / HOUR); const n = Math.round(at.hour); onhour(start(n), leaving(n)); onrest(start(n), leaving(n)) } else at.go((seconds - day) / HOUR, .5) },
    /** The minutes go by: whoever leaves now, leaves a little later. */
    tick(moment) {
      const next = Math.floor(moment / 60) * 60, i = Math.round(at.hour)
      if (!way || next === now || at.held) return
      const before = leaving(i); now = next
      if (day === midnight(now) && first !== Math.floor((now - day) / HOUR)) fill(at.hour); else draw(at.hour)
      const n = Math.round(at.hour); if (leaving(n) !== before) { onmove(leaving(at.hour)); onhour(start(n), leaving(n)) }
    },
    get held() { return at.held }, get at() { return start(Math.round(at.hour)) }, get leaving() { return leaving(at.hour) },
    option: seconds => options.get(seconds), rainWords,
    /** Once, the first time: the handle moves a little so that it is clear that it slides. */
    hint() { if (calm.matches) return; thumb.animate([{ translate: '0' }, { translate: '26px' }, { translate: '-12px' }, { translate: '0' }], { duration: 1500, easing: 'cubic-bezier(.45,0,.2,1)', delay: 500 }) },
  }
}
