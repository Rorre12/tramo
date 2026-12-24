// Movement: a real damped spring, the sheet that is pulled with a finger and the bar of hours.
// No library: everything here is the exact solution of a mass on a spring, so a slow phone that
// drops frames ends in the same place as a fast one.

export const calm = matchMedia('(prefers-reduced-motion: reduce)')
export const clamp = (v, a, b) => Math.min(b, Math.max(a, v))
export const mix = (a, b, t) => a + (b - a) * t
export const smooth = (a, b, x) => { const t = clamp((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t) }

/** One exact step. s = {x, v}, dt in seconds, w = 2π / response, z = damping (1 or more never bounces). */
export function springStep(s, to, dt, w, z) {
  const d = s.x - to, v = s.v
  if (z < 1) {
    const wd = w * Math.sqrt(1 - z * z), e = Math.exp(-z * w * dt), c = Math.cos(wd * dt), n = Math.sin(wd * dt), b = (v + z * w * d) / wd
    s.x = to + e * (d * c + b * n)
    s.v = e * ((b * wd - z * w * d) * c - (d * wd + z * w * b) * n)
  } else {
    const b = v + w * d, e = Math.exp(-w * dt)
    s.x = to + (d + b * dt) * e
    s.v = (b - w * (d + b * dt)) * e
  }
}

/** A value that always knows where it is and how fast it goes: that is why it can be caught halfway. */
export function spring(x, paint, { near = .5, slow = 10 } = {}) {
  const s = { x, v: 0 }
  let to = x, w = 1, z = 1, raf = 0, last = 0, rest = null
  const stop = () => { const done = rest; rest = null; done?.() }
  const tick = now => {
    springStep(s, to, clamp(now - last, 0, 64) / 1000, w, z) // the clock of the frame may be behind performance.now()
    last = Math.max(last, now)
    if (Math.abs(s.x - to) < near && Math.abs(s.v) < slow) { s.x = to; s.v = 0; raf = 0; paint(to); return stop() }
    raf = requestAnimationFrame(tick)
    paint(s.x)
  }
  const hold = (x = s.x) => { cancelAnimationFrame(raf); raf = 0; s.x = to = x; s.v = 0; paint(x) }
  /** Returns a promise that ends when it rests (or when something else takes it). */
  const go = (target, { v = s.v, response = .26, damping = 1 } = {}) => {
    stop()
    if (calm.matches) { hold(target); return Promise.resolve() }
    to = target; s.v = v; w = 2 * Math.PI / response; z = damping
    if (!raf) { last = performance.now(); raf = requestAnimationFrame(tick) }
    return new Promise(done => { rest = done })
  }
  return { hold, go, get x() { return s.x }, get v() { return s.v }, get moving() { return raf !== 0 } }
}

/** Speed over the last 100 ms, in px/s. Over 40 ms without moving is a still finger. */
function tracker() {
  let p = []
  return {
    reset() { p = [] },
    add(t, y) { p.push({ t, y }); while (t - p[0].t > 100) p.shift() },
    velocity(now) { const a = p[0], b = p.at(-1); return !a || a.t === b.t || now - b.t > 40 ? 0 : (b.y - a.y) / (b.t - a.t) * 1000 },
  }
}

// The rubber band past the last stop: pulling 100 px moves about 50.
const GIVE = .55
const rubber = (x, size) => x * size * GIVE / (size + GIVE * x)
const unrubber = (y, size) => y * size / (GIVE * (size - y))
const slowed = (x, size) => GIVE * size * size / (size + GIVE * x) ** 2

const gesture = { owner: null } // one finger, one owner
const claim = who => (gesture.owner ??= who) === who

let buzzed = 0
/** A tick under the finger, where the phone allows it (Android). Never more than one every 40 ms. */
export function buzz(ms = 8) {
  const now = performance.now()
  if (now - buzzed > 40) { buzzed = now; navigator.vibrate?.(ms) }
}

const FLICK = 500, AHEAD = .2, MEANT = 44 // px/s; how many seconds ahead that speed is taking it; and px that are already an intention
/** Let go slowly it settles without bouncing; the harder it is thrown, the more it bounces. */
const feel = v => { const t = smooth(FLICK * .4, FLICK * 1.6, Math.abs(v)); return { response: mix(.344, .26, t), damping: mix(.94, .65, t) } }

/**
 * A sheet that rests at some stops. stops() gives how far down it is at each one, from open (0) to low.
 * It follows the finger, keeps its speed when let go and lands where that speed was taking it.
 */
export function sheet({ el, body, stops, at = stops().length - 1, onmove = () => {}, onlevel = () => {} }) {
  const SLOP = 10, track = tracker()
  let tops = stops().map(Math.round), level = at, drag = null, pull = null, size = el.offsetHeight, ended = -1e9, off = false
  const s = spring(tops[level], y => { if (off) return; el.style.transform = `translate3d(0,${y.toFixed(2)}px,0)`; onmove(y) })
  const soft = y => y < tops[0] ? tops[0] - rubber(tops[0] - y, size) : y > tops.at(-1) ? tops.at(-1) + rubber(y - tops.at(-1), size) : y
  const hard = y => y < tops[0] ? tops[0] - unrubber(tops[0] - y, size) : y > tops.at(-1) ? tops.at(-1) + unrubber(y - tops.at(-1), size) : y
  const nearest = y => tops.reduce((best, t, i) => Math.abs(t - y) < Math.abs(tops[best] - y) ? i : best, 0)
  const set = i => { if (i !== level && i > 0) body.scrollTop = 0; level = i; el.dataset.level = i; onlevel(i) }
  const go = (i, v = 0) => { set(i); return s.go(tops[i], { v, ...feel(v) }) }
  const down = (id, x, y, t) => {
    if (drag || off) return
    gesture.owner = null; pull = null; size = el.offsetHeight
    drag = { id, x, y, from: hard(s.x), caught: s.moving, on: false, level }
    if (drag.caught) s.hold()
    track.reset(); track.add(t, y)
  }
  const move = (x, y, t) => {
    track.add(t, y)
    if (!drag.on) {
      const d = y - drag.y, slop = drag.caught ? 1 : SLOP
      if (Math.abs(d) < slop || Math.abs(x - drag.x) > Math.abs(d) || !claim('sheet')) return
      drag.on = true; drag.y += Math.sign(d) * slop // discounted: the sheet does not jump
    }
    drag.raw = drag.from + y - drag.y
    s.hold(soft(drag.raw))
  }
  const up = (t, cancelled) => {
    const { on, caught, raw, from, level: was } = drag
    drag = null
    if (!on) { if (caught) go(nearest(s.x)); return }
    ended = t
    let v = cancelled ? 0 : track.velocity(t)
    const y = s.x, near = nearest(y + v * AHEAD), way = Math.sign(raw - from), next = v > 0 ? tops.findIndex(p => p > y) : tops.findLastIndex(p => p < y)
    let i = near
    if (Math.abs(v) >= FLICK && next >= 0) i = v > 0 ? Math.max(near, next) : Math.min(near, next)
    else if (near === was && Math.abs(raw - from) > MEANT && v * way > -60) i = clamp(was + way, 0, tops.length - 1) // slow and short, but it was on purpose
    if (raw < tops[0]) v *= slowed(tops[0] - raw, size); else if (raw > tops.at(-1)) v *= slowed(raw - tops.at(-1), size)
    go(i, v)
  }
  // The handle, and the mouse everywhere: pointer events
  el.addEventListener('pointerdown', e => {
    if (!e.isPrimary || e.button || e.pointerType === 'touch' && body.contains(e.target)) return
    if (e.pointerType === 'mouse' && level === 0 && body.contains(e.target)) return // text can be selected with the mouse
    down(e.pointerId, e.clientX, e.clientY, e.timeStamp)
  })
  el.addEventListener('pointermove', e => {
    if (e.pointerId !== drag?.id) return
    const was = drag.on
    move(e.clientX, e.clientY, e.timeStamp)
    if (!was && drag.on) el.setPointerCapture(e.pointerId)
  })
  for (const type of ['pointerup', 'pointercancel']) el.addEventListener(type, e => { if (e.pointerId === drag?.id) up(e.timeStamp, type === 'pointercancel') })
  // A finger on the content: touch events, because Safari cancels the pointer as soon as it wants the gesture
  const mine = e => [...e.changedTouches].find(p => 'finger' + p.identifier === drag?.id)
  body.addEventListener('touchstart', e => { const p = e.changedTouches[0]; if (e.touches.length === 1) down('finger' + p.identifier, p.clientX, p.clientY, e.timeStamp) }, { passive: true })
  body.addEventListener('touchmove', e => {
    const p = mine(e)
    if (!p) return
    if (e.touches.length > 1) return up(e.timeStamp, true) // two fingers are a zoom
    if (level === 0 && pull === null) { // open: is it for the content or for the sheet? Safari decides at 5 px
      const dx = Math.abs(p.clientX - drag.x), dy = p.clientY - drag.y
      if (Math.hypot(dx, dy) < 5) return
      pull = body.scrollTop <= 0 && dy > dx
      if (!pull) { const { caught } = drag; drag = null; if (caught) go(nearest(s.x)); return }
    }
    move(p.clientX, p.clientY, e.timeStamp)
    if (e.cancelable && (pull || drag.on)) e.preventDefault() // not before: in Safari it would kill the tap
  }, { passive: false })
  for (const type of ['touchend', 'touchcancel']) body.addEventListener(type, e => { if (mine(e)) up(e.timeStamp, type === 'touchcancel') }, { passive: true })
  el.addEventListener('click', e => { if (e.timeStamp - ended < 120) { e.preventDefault(); e.stopPropagation() } }, true) // letting go is not a tap
  el.dataset.level = level; s.hold()
  return {
    go, get level() { return level }, get y() { return s.x }, get stops() { return tops },
    /** Turned off on wide screens, where the same content is a column. */
    resize(disabled) {
      off = disabled
      if (off) { s.hold(tops[level]); el.style.transform = ''; return }
      tops = stops().map(Math.round)
      if (!drag) s.hold(tops[level])
    },
  }
}

/**
 * The bar of hours. paint(h) runs every frame with decimals, tick(n) when a new hour is reached and commit(n) when
 * the finger is lifted. The native range stays on top for the keyboard and screen readers.
 */
export function scrubber({ bar, input, count, least = () => 0, paint, tick, commit, onhold = () => {} }) {
  const SLOP = 6
  let g = null, raf = 0, last = 0, want = 0, shown = +input.value, whole = shown
  const at = x => clamp((x - g.left) / g.width * count() - .5, least(), count() - 1)
  const draw = h => { shown = h; paint(h); const n = Math.round(h); if (n !== whole) { whole = n; tick(n) } }
  const s = spring(shown, draw, { near: .01, slow: .2 })
  const settle = (n, response = .2) => { s.hold(shown); const done = s.go(n, { response }); commit(n); return done }
  const frame = now => {
    g.gap *= Math.exp(-Math.max(0, now - last) / 40); last = Math.max(last, now) // it reaches the finger without a jump
    if (Math.abs(g.gap) < .02) g.gap = 0
    draw(want + g.gap)
    raf = g.gap ? requestAnimationFrame(frame) : 0
  }
  bar.addEventListener('pointerdown', e => {
    if (g || !e.isPrimary || e.button) return
    const r = bar.getBoundingClientRect() // measured once per gesture
    gesture.owner = null
    g = { id: e.pointerId, x: e.clientX, y: e.clientY, left: r.left, width: r.width, gap: 0, on: false, was: whole }
  })
  bar.addEventListener('pointermove', e => {
    if (e.pointerId !== g?.id) return
    if (!g.on) {
      const dx = Math.abs(e.clientX - g.x)
      if (dx < SLOP || dx < Math.abs(e.clientY - g.y) || !claim('hours')) return
      g.on = true; g.gap = shown - at(e.clientX); last = performance.now()
      s.hold(shown); onhold(true)
      bar.setPointerCapture(e.pointerId)
    }
    want = at(e.clientX)
    raf ||= requestAnimationFrame(frame)
  })
  const end = e => {
    if (e.pointerId !== g?.id) return
    const { on, was } = g, tap = !on && e.type === 'pointerup' && gesture.owner === null
    const n = on ? Math.round(want) : tap ? Math.round(at(e.clientX)) : was
    cancelAnimationFrame(raf); raf = 0; g = null
    input.value = n
    if (on) onhold(false)
    if (on || tap) settle(n, on ? .2 : .32)
  }
  bar.addEventListener('pointerup', end); bar.addEventListener('pointercancel', end)
  input.addEventListener('mousedown', e => { e.preventDefault(); input.focus({ preventScroll: true }) }) // the range does not move on its own
  input.addEventListener('input', () => { if (!g) settle(clamp(+input.value, least(), count() - 1)) })
  return {
    get hour() { return shown }, get held() { return Boolean(g?.on) },
    go: (n, response) => { input.value = n; return settle(n, response) },
    /** Another day or trip: no movement, the same bar with other hours. */
    jump(h) { cancelAnimationFrame(raf); raf = 0; whole = Math.round(h); shown = h; input.value = whole; s.hold(h) },
  }
}

/** Runs step(t) with t from 0 to 1. Calling the returned function stops it. */
export function animate(ms, step, done = () => {}) {
  if (calm.matches || ms <= 0) { step(1); done(); return () => {} }
  let raf = 0, began = null
  const tick = now => {
    began ??= now
    const t = clamp((now - began) / ms, 0, 1)
    step(t)
    if (t < 1) raf = requestAnimationFrame(tick); else done()
  }
  raf = requestAnimationFrame(tick)
  return () => cancelAnimationFrame(raf)
}
export const inOut = t => t < .5 ? 4 * t ** 3 : 1 - (2 - 2 * t) ** 3 / 2
export const out = t => 1 - (1 - t) ** 3

// ---- From the profile of the trip to its road on the map

const world = ([lon, lat]) => [(180 + lon) / 360, (180 - 180 / Math.PI * Math.log(Math.tan(Math.PI / 4 + lat * Math.PI / 360))) / 360]

/** Where MapLibre would put some points if it fitted them in a box, without having to load it. */
export function fit(points, W, H, pad, around = points) {
  const p = points.map(world), all = around.map(world), x = all.map(q => q[0]), y = all.map(q => q[1])
  const x0 = Math.min(...x), x1 = Math.max(...x), y0 = Math.min(...y), y1 = Math.max(...y)
  const w = W - pad.left - pad.right, h = H - pad.top - pad.bottom, s = Math.min(w / (x1 - x0 || 1e-9), h / (y1 - y0 || 1e-9))
  return p.map(q => [(q[0] - (x0 + x1) / 2) * s + pad.left + w / 2, (q[1] - (y0 + y1) / 2) * s + pad.top + h / 2])
}

const legs = line => { // every segment as a length and a heading, without jumps of a whole turn
  let last = 0
  return line.slice(1).map(([x, y], i) => {
    const dx = x - line[i][0], dy = y - line[i][1], long = Math.hypot(dx, dy)
    if (long > 1e-6) { const turn = Math.atan2(dy, dx); last = turn - Math.round((turn - last) / (2 * Math.PI)) * 2 * Math.PI }
    return [long, last]
  })
}
const mean = s => s.reduce((a, [l, g]) => a + l * g, 0) / (s.reduce((a, [l]) => a + l, 0) || 1)
const box = p => { const x = p.map(q => q[0]), y = p.map(q => q[1]); return [Math.min(...x), Math.min(...y), Math.max(...x), Math.max(...y)] }
const middle = b => [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2]

/** Bends a line into another like a wire: moving each point straight would crumple the trips to the west. */
export function bend(A, B, W, H, edge = 12) {
  const a = legs(A), b = legs(B), spin = Math.round((mean(a) - mean(b)) / (2 * Math.PI)) * 2 * Math.PI // the short way round
  const from = middle(box(A)), to = middle(box(B))
  return t => {
    if (t <= 0) return A
    if (t >= 1) return B
    let x = 0, y = 0
    const line = [[0, 0]]
    for (let i = 0; i < a.length; i++) {
      const long = mix(a[i][0], b[i][0], t), turn = mix(a[i][1], b[i][1] + spin, t)
      line.push([x += long * Math.cos(turn), y += long * Math.sin(turn)])
    }
    const c = box(line), [mx, my] = middle(c), k = Math.min(1, (W - 2 * edge) / (c[2] - c[0] || 1), (H - 2 * edge) / (c[3] - c[1] || 1))
    const cx = mix(from[0], to[0], t), cy = mix(from[1], to[1], t), w = (c[2] - c[0]) * k / 2, h = (c[3] - c[1]) * k / 2, soft = Math.min(1, 7 * t, 7 * (1 - t)) // always inside the window, except where it starts and ends
    const dx = (Math.max(0, edge - cx + w) - Math.max(0, cx + w - W + edge)) * soft, dy = (Math.max(0, edge - cy + h) - Math.max(0, cy + h - H + edge)) * soft
    return line.map(p => [(p[0] - mx) * k + cx + dx, (p[1] - my) * k + cy + dy])
  }
}
