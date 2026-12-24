// The landscape. The mountain in front is the real relief of the way, the ones behind are the real mountains beside it,
// and every column has the light and the weather of the moment in which you go by.
import { RADIUS, drawCar, parked } from './car.js'
import { COLUMNS, EXTRA, TINTS, createLand } from './land.js'
import { animate, calm, clamp, inOut, mix, out, smooth, spring } from './motion.js'
import { createRain } from './rain.js'
import { ROWS, VEIL, rgb, textOver, tones, under } from './sky.js'
import { airAt, heightAt, hourOf, minuteAt, moonAt, nearest, sunAt } from './way.js'

const TOP = 3000                       // metres at the top of the scale, the same for every trip
const EDGE = .06                       // free width at each side of the road
const ROOM = 1 - 2 * EDGE, WIDE = 1 + 2 * EXTRA
const FAR = [[1, 1], [.56, .84], [.34, .66], [.18, .46]] // how much each ridge follows the camera: zoom and place
const LESS = [1, .95, .87, .79]          // what is far looks lower, and leaves some sky for the sun and the moon
const ARC = .37                        // of the width: from the middle of the sky to where the sun and the moon rise and set

const place = u => (u + EXTRA) / WIDE
const uOf = (i, n) => (i + .5) / n * WIDE - EXTRA

function soften(list, sigma) {
  const reach = Math.ceil(sigma * 3), weight = Array.from({ length: reach + 1 }, (_, i) => Math.exp(-i * i / (2 * sigma * sigma)))
  return list.map((_, i) => {
    let sum = 0, all = 0
    for (let d = -reach; d <= reach; d++) { const w = weight[Math.abs(d)]; sum += w * list[clamp(i + d, 0, list.length - 1)]; all += w }
    return sum / all
  })
}
function spline(list, p) { // Catmull-Rom: it goes through every point without corners
  const i = clamp(Math.floor(p), 0, list.length - 2), t = clamp(p - i, 0, 1)
  const [a, b, c, d] = [list[Math.max(0, i - 1)], list[i], list[i + 1], list[Math.min(list.length - 1, i + 2)]]
  return b + .5 * t * (c - a + t * (2 * a - 5 * b + 4 * c - d + t * (3 * (b - c) + d - a)))
}
function rough(x) { // a mountain is never a smooth line: this only decorates the ones behind
  const wave = (f, s) => { const p = x * f + s, i = Math.floor(p), t = p - i, h = n => { const v = Math.sin(n * 127.1 + s * 311.7) * 43758.5453; return v - Math.floor(v) }; return mix(h(i), h(i + 1), t * t * (3 - 2 * t)) - .5 }
  return wave(26, 1) + wave(61, 2) * .5 + wave(131, 3) * .28
}
/** The four ridges of a way, from 0 to 1, for every column of the picture. */
export function ridges(way) {
  const road = soften(way.relief.map(p => p[1]), 1.5), bands = way.mountains.bands.map(b => soften(b, .7)), all = new Float32Array(COLUMNS * 4)
  for (let i = 0; i < COLUMNS; i++) {
    const u = uOf(i, COLUMNS), side = clamp((u + .1) / 1.2, 0, 1) * 63
    const behind = bands.map((b, k) => spline(b, side) + rough(u + k * 3.7) * (60 + 45 * k))
    const beyond = u < 0 ? -u : u > 1 ? u - 1 : 0, h = spline(road, clamp(u, 0, 1) * (road.length - 1))
    all[i * 4] = mix(h, behind[0] * .9, smooth(0, .2, beyond)) / TOP
    behind.forEach((v, k) => { all[i * 4 + k + 1] = v / TOP })
  }
  return all
}

export function createScene({ canvas, over, onsky = () => {}, onplace = () => {}, onmove = () => {} }) {
  const pen = over.getContext('2d')
  let lost = false
  const land = createLand(canvas, gone => { lost = gone; if (!gone) { shapes = colours = true; wake() } })
  const flat = land ? null : canvas.getContext('2d')

  let W = 1, H = 1, bottom = 1, narrow = true, framed = false, ground = 1, span = 1, meadow = 1, near = 1, sharp = 2
  let way = null, leaving = 0, walls = []
  const shown = new Float32Array(COLUMNS * 4), tint = new Uint8Array(TINTS * ROWS * 4), air = new Float32Array(TINTS * 4), wind = new Float32Array(TINTS), wet = new Float32Array(TINTS)
  const cam = { zx: 1, zy: 1, u: .5, dy: 0 }
  const look = { push: 0 }                                   // a few pixels of parallax
  const veil = { dark: false, much: 0, box: null, all: [] }  // behind the words of the sky, and where they and the buttons are
  const show = { rise: 1, road: 1, rain: 1, car: 1, line: null, land: 1 } // what the entrance and the map move
  let shapes = true, colours = true, sun = null, blend = null // what changed since the last frame
  const owed = { heights: true, colours: true }              // what the graphics card has not received: while the map covers the land it gets nothing

  // ---- Where things are

  const zoom = k => 1 + (cam.zx - 1) * FAR[k][0], tall = k => span * LESS[k] * (1 + (cam.zy - 1) * FAR[k][0])
  const mid = k => { const half = .5 / (ROOM * zoom(k)); return half > .64 ? .5 : clamp(.5 + (cam.u - .5) * FAR[k][1], half - EXTRA + .005, 1 + EXTRA - .005 - half) }
  const up = k => [0, .022, .052, .086][k] * bottom
  const late = k => (1 - out(clamp(show.rise * 1.6 - (3 - k) * .14, 0, 1))) * (34 + 16 * k)
  const base = k => ground + cam.dy * FAR[k][0] - up(k) + late(k)
  const xOf = u => W / 2 + (u - mid(0)) * W * ROOM * cam.zx - look.push
  const uAt = x => (x + look.push - W / 2) / (W * ROOM * cam.zx) + mid(0)
  const high = (k, u) => { const p = clamp(place(u) * COLUMNS - .5, 0, COLUMNS - 1.001), i = Math.floor(p); return mix(shown[i * 4 + k], shown[i * 4 + 4 + k], p - i) }
  const crest = (k, x) => base(k) - high(k, (x + look.push * FAR[k][1] - W / 2) / (W * ROOM * zoom(k)) + mid(k)) * tall(k)
  const floor = x => base(0) - high(0, uAt(x)) * tall(0)
  const at = u => leaving + minuteAt(way, clamp(u, 0, 1) * way.long) * 60
  const scale = () => (narrow ? 12.5 : 19) * Math.min(1.5, .75 + cam.zx * .25)

  // ---- The light and the weather of every column

  function weather() {
    const fresh = { tint: new Uint8Array(TINTS * ROWS * 4), air: new Float32Array(TINTS * 4), wind: new Float32Array(TINTS), wet: new Float32Array(TINTS) }
    const [a, b] = [way.line[0], way.line.at(-1)], heading = Math.atan2(b[0] - a[0], b[1] - a[1])
    const airs = Array.from({ length: TINTS }, (_, j) => { const km = clamp(uOf(j, TINTS), 0, 1) * way.long, time = leaving + minuteAt(way, km) * 60; return { s: sunAt(time), ...airAt(way, km, time) } })
    const falls = airs.map(w => 1 - Math.exp(-(w.mm ?? 0) / 3.2)), covers = soften(airs.map(w => Math.max(w.cover ?? 0, .8 * smooth(0, .12, w.mm ?? 0))), 7), rains = soften(falls, 3.5) // where it rains there are clouds, and the sky does not change from one step to the next
    const colours = airs.map(({ s }, j) => under(tones(s), clamp(Math.max(0, covers[j] - .35) * .5 + rains[j] * .85, 0, 1), s.height))
    ;[13, 9, 5].forEach((wide, r) => [0, 1, 2].forEach(n => soften(colours.map(c => c[r][n]), wide).forEach((v, j) => { (colours[j][r] = [...colours[j][r]])[n] = v }))) // the night comes in low: above, the sky changes little by little
    for (let j = 0; j < TINTS; j++) {
      const w = airs[j], { s } = w, cover = covers[j], mm = w.mm ?? 0, rain = rains[j], c = colours[j]
      for (let r = 0; r < ROWS; r++) { const v = rgb(c[r]), at = (r * TINTS + j) * 4; fresh.tint[at] = v[0]; fresh.tint[at + 1] = v[1]; fresh.tint[at + 2] = v[2]; fresh.tint[at + 3] = 255 }
      fresh.air[j * 4] = Math.max(cover, rain * .9); fresh.air[j * 4 + 1] = rain
      fresh.air[j * 4 + 2] = clamp((clamp(((w.humidity ?? 60) - 78) / 22, 0, 1) * .8 + rain * .4), 0, 1); fresh.air[j * 4 + 3] = smooth(-3, -11, s.height)
      fresh.wet[j] = mm; fresh.wind[j] = clamp((w.wind ?? 0) / 3.6 * Math.cos((way.breeze ?? 0) - heading), -9, 9)
    }
    const t = blend ? inOut(blend.t) : 1
    for (const key of ['tint', 'air', 'wind', 'wet']) { const to = { tint, air, wind, wet }[key], from = blend?.from[key]; for (let i = 0; i < to.length; i++) to[i] = t < 1 ? mix(from[i], fresh[key][i], t) : fresh[key][i] }
  }
  const column = (list, x) => { const p = clamp(place(uAt(x)) * TINTS - .5, 0, TINTS - 1.001), i = Math.floor(p); return mix(list[i], list[i + 1], p - i) }

  /** The sun and the moon share one arc, from left to right like the bar of hours: the finger takes them along.
      On the picture it is also later to the right, so each one is over the part of the road that is at its own hour. */
  function follow(body) {
    let low = -.4, high = 1.4
    for (let i = 0; i < 14; i++) { const half = (low + high) / 2; .5 + ARC * body(at(uAt(half * W))).side > half ? low = half : high = half }
    return { x: low * W, ...body(at(uAt(low * W))) }
  }
  /** The top of the highest arc that never passes behind the words or the buttons. */
  function summit(left, right, big) {
    const gap = big + 9, last = Math.min(left, right) - big * .9
    const free = top => { for (let s = -1; s <= 1.01; s += .1) { const x = W * (.5 + ARC * s), low = mix(left, right, (s + 1) / 2), y = low - (low - top) * (1 - s * s); if (veil.all.some(([a, b, c, d]) => x > a - gap && x < c + gap && y > b - gap && y < d + gap)) return false } return true }
    for (let top = big + 14; top < last; top += 6) if (free(top)) return top
    return last
  }
  let peak = null
  function lights(dt) {
    const rim = x => { let y = 0; for (let i = -3; i <= 3; i++) y += crest(3, x + i * W * .03); return y / 7 } // the far mountains without their stones
    const left = rim(W * (.5 - ARC)), right = rim(W * (.5 + ARC)), big = narrow ? 19 : 25, wanted = summit(left, right, big)
    peak = peak == null || calm.matches ? wanted : mix(peak, wanted, 1 - Math.exp(-dt * 5))
    const put = ({ x, side, height }, size) => {
      const low = mix(left, right, (x / W - .5 + ARC) / (2 * ARC)), y = height > 0 ? low - (low - peak) * (1 - side * side) : low - height * 7
      const near = veil.all.reduce((least, [a, b, c, d]) => Math.min(least, Math.hypot(Math.max(a - x, 0, x - c), Math.max(b - y, 0, y - d))), 99) // without room for the arc, it goes out next to the words
      return [x, y, size * (1 + .3 * smooth(16, 0, height)), smooth(size * .5, size + 5, near)]
    }
    const day = follow(sunAt), night = follow(moonAt), disc = put(day, big), moon = put(night, big * .84)
    disc[3] *= smooth(-9, -1, day.height); moon[3] *= smooth(-3, 2, night.height) * column4(3, moon[0])
    sun = { x: disc[0], y: disc[1], e: day.height, disc, moon, age: night.age, lean: night.lean }
  }

  // ---- What is painted over the land: the road, the lights of the towns, the van and the rain

  const lamp = Object.assign(document.createElement('canvas'), { width: 48, height: 48 })
  { const g = lamp.getContext('2d'), light = g.createRadialGradient(24, 24, 0, 24, 24, 24); light.addColorStop(0, '#fff3cf'); light.addColorStop(.12, '#ffe09a'); light.addColorStop(.26, 'rgb(255 205 110 / .42)'); light.addColorStop(1, 'rgb(255 190 80 / 0)'); g.fillStyle = light; g.fillRect(0, 0, 48, 48) }

  const rain = createRain(calm.matches ? 260 : 620)
  let many = 1
  const env = () => ({ W, bottom: Math.min(H, bottom + 26), mm: x => column(wet, x) * show.rain, wind: x => column(wind, x) + (moving ? -speedOf : 0), floor: x => Math.min(floor(x), bottom + 20) })
  function road() {
    const until = show.road, wall = walls.length ? Math.min(...walls) / way.long : 1, step = Math.max(.002, 2.4 / (W * ROOM * cam.zx))
    const trace = (from, to) => { pen.beginPath(); for (let u = from; u < to; u += step) { const x = xOf(u); if (x < -30 || x > W + 30) continue; pen.lineTo(x, floor(x) + 1) } const x = xOf(to); if (x > -30 && x < W + 30) pen.lineTo(x, floor(x) + 1) }
    pen.lineCap = pen.lineJoin = 'round'
    const thick = (narrow ? 5 : 6) * Math.min(1.4, .8 + cam.zx * .2)
    trace(0, Math.min(until, wall))
    pen.lineWidth = thick + 4; pen.strokeStyle = 'rgb(4 26 24 / .5)'; pen.stroke()
    pen.lineWidth = thick; pen.strokeStyle = '#ffb429'; pen.stroke()
    if (until > wall) { trace(wall, until); pen.setLineDash([.1, thick * 2]); pen.lineWidth = thick - .5; pen.strokeStyle = 'rgb(255 255 255 / .8)'; pen.stroke(); pen.setLineDash([]) }
  }
  function towns() {
    for (const stop of way.stops) {
      const u = stop.km / way.long, x = xOf(u), night = column4(3, x)
      if (night < .05 || x < -40 || x > W + 40 || show.road < u) continue
      const count = clamp(Math.round(Math.log10(stop.people || 200) * 3.2 - 5), 2, 13)
      for (let i = 0; i < count; i++) {
        const a = Math.sin((stop.i + 1) * 91.7 + i * 47.3) * 43758.5, r = a - Math.floor(a), b = Math.sin(i * 12.9 + stop.i * 78.2) * 24634.6, q = b - Math.floor(b)
        const dx = (r - .5) * (14 + count * 4.2) * Math.sqrt(cam.zx), y = floor(x + dx) + 7 + q * (7 + count) * Math.sqrt(cam.zx)
        const wide = 9 + 7 * r
        pen.globalAlpha = show.land * night * (.55 + .45 * q); pen.drawImage(lamp, x + dx - wide / 2, y - wide / 2, wide, wide)
      }
    }
    pen.globalAlpha = show.land
  }
  const column4 = (part, x) => { const p = clamp(place(uAt(x)) * TINTS - .5, 0, TINTS - 1.001), i = Math.floor(p); return mix(air[i * 4 + part], air[i * 4 + 4 + part], p - i) }

  // ---- The van

  let km = 0, pose = null, moving = null, speedOf = 0, turned = 0
  const car = spring(0, u => { const before = km; km = clamp(u, 0, 1) * way.long; turned += (km - before) / way.long * W * ROOM * cam.zx / (RADIUS * scale()); wake(); tell() }, { near: .0004, slow: .002 })
  const tell = () => onplace(here())
  /** What there is where the van is. */
  function here() {
    const time = leaving + minuteAt(way, km) * 60, stop = nearest(way, km), x = xOf(km / way.long)
    return { km, at: time, height: heightAt(way, km), stop, close: Math.abs(stop.km - km) < Math.max(1.5, way.long * .012), air: hourOf(way, stop, time), x, y: Math.min(floor(x), pose && moving ? pose.y + RADIUS * scale() : 1e9), tall: scale() * 2 + 14 }
  }

  // ---- Painting

  let raf = 0, sleep = 0, last = 0, busy = 0, touched = performance.now(), away = false, slowFrames = 0, heavy = 0
  const raining = () => show.rain > .02 && show.land > .2 && wet.some((v, j) => v > .02 && uOf(j, TINTS) > -.05 && uOf(j, TINTS) < 1.05)
  const resting = now => now - touched > 60000 && !moving && !busy
  let drizzle = 1 // the rain also rests when nobody has touched anything for a minute
  function wake() { if (!raf && !away) { clearTimeout(sleep); raf = requestAnimationFrame(frame) } }
  function touch() { const slept = resting(performance.now()); touched = performance.now(); if (slept) wake() }

  function frame(now) {
    raf = 0
    if (!way || lost) return
    const dt = clamp((now - last) / 1000, 0, .05), was = last
    last = now
    moving?.fn?.(dt)
    if (colours) weather()
    owed.heights ||= shapes; owed.colours ||= colours
    lights(dt)
    const dpr = Math.min(devicePixelRatio || 1, sharp)
    if (show.land > .003) {
      if (land) {
        if (owed.heights) land.heights(shown)
        if (owed.colours) { land.colours(tint); land.weather(air) }
        owed.heights = owed.colours = false
        const values = { size: [W, canvas.height / dpr], px: dpr, time: calm.matches ? 12 : now / 1000 % 5000, span, sky: skyline(), meadow: meadow + cam.dy * 1.2 + late(0) * 1.4, age: sun.age, lean: sun.lean, drift: drift(), slant: wind[TINTS >> 1] * .06, near: near * Math.sqrt(cam.zy),
          zoom: [0, 1, 2, 3].map(k => zoom(k) * ROOM), mid: [0, 1, 2, 3].map(mid), push: FAR.map(f => look.push * f[1]), base: [0, 1, 2, 3].map(base), tall: [0, 1, 2, 3].map(tall),
          sun: sun.disc, high: sun.e, moon: sun.moon, veil: [...VEIL[veil.dark ? 'dark' : 'light'].map(v => v / 255), veil.much], under: veil.box?.[3] ?? -999 }
        if (veil.box && show.land === 1 && (stale || now - looked > 700) && land.look(values, veil.box)) { looked = now; stale = false }
        land.draw(values)
      } else plain()
    }
    stale ||= colours
    const text = land ? judged(land.seen()) : colours && textOver(words(), veil.dark)
    if (text) { if (text.dark !== veil.dark) { onsky(text); stale = true } goal = text.veil; veil.dark = text.dark }
    const soon = calm.matches ? 1 : 1 - Math.exp(-dt * 11)
    veil.much = mix(veil.much, veil.box ? goal : 0, soon); gloom = mix(gloom, veil.dark ? 1 : 0, soon)
    if (shapes || busy || moving || cam.zx !== 1) onmove(way)
    shapes = colours = false

    const falls = raining(), asleep = resting(now)
    drizzle = clamp(drizzle + (asleep ? -dt * .8 : dt * 2), 0, 1)
    pen.setTransform(ratio, 0, 0, ratio, 0, 0); pen.clearRect(0, 0, W, H)
    if (show.land > .003) {
      pen.globalAlpha = show.land
      towns(); road()
      if (show.car > .01) {
        pen.globalAlpha = show.land * show.car
        const size = scale()
        pose = moving?.pose ?? parked(floor, xOf(km / way.long), size, turned)
        drawCar(pen, pose, size, smooth(.15, .7, column4(3, pose.x)))
      }
      if (falls && drizzle > 0) {
        pen.globalAlpha = show.land * drizzle
        const e = env()
        if (!calm.matches) rain.step(dt, e, many)
        else if (!still) { for (let i = 0; i < 40; i++) rain.step(.05, e, many); still = true }
        rain.draw(pen, e, many)
      }
      pen.globalAlpha = 1
    }
    if (show.line) wire(show.line)

    // A slow phone gets fewer pixels before it gets fewer frames
    if (was && now - was > 26 && now - was < 120 && (busy || moving || falls)) { if (++slowFrames > 24 && sharp > .8) { sharp = Math.max(.8, sharp - .25); slowFrames = 0; size() } } else slowFrames = Math.max(0, slowFrames - .3)
    heavy = mix(heavy, now - was, .1)
    if (away) return
    if (busy || moving || falls && drizzle > 0 && !calm.matches || land?.looking) raf = requestAnimationFrame(frame)
    else if (!asleep && !calm.matches) sleep = setTimeout(wake, 62) // the clouds, the mist and the stars do not need more
  }
  let still = false, goal = 0, gloom = 0, looked = -1e9, stale = true
  const judged = seen => seen && textOver(seen, veil.dark)
  const drift = () => clamp(4 + Math.abs(wind[TINTS >> 1]) * 1.6, 4, 16) * (wind[TINTS >> 1] < 0 ? 1 : -1)
  const skyline = () => { let y = 0; for (let i = 0; i < 9; i++) y += crest(3, W * (i + .5) / 9); return Math.max(60, y / 9 + 12) }
  function wire(points) {
    pen.lineCap = pen.lineJoin = 'round'; pen.beginPath(); points.forEach(p => pen.lineTo(p[0], p[1]))
    pen.lineWidth = 9; pen.strokeStyle = 'rgb(255 255 255 / .92)'; pen.stroke()
    pen.lineWidth = 5; pen.strokeStyle = '#ffb429'; pen.stroke()
  }
  function plain() { // without WebGL2: the same shapes and colours, without mist, plants or clouds
    const dpr = canvas.height / (framed ? H : Math.min(H, bottom + 70)), at = (row, x) => { const j = clamp(Math.round(place(uAt(x)) * TINTS), 0, TINTS - 1), i = (row * TINTS + j) * 4; return `rgb(${tint[i]} ${tint[i + 1]} ${tint[i + 2]})` }
    flat.setTransform(dpr, 0, 0, dpr, 0, 0)
    for (let x = 0; x < W; x += 6) { const g = flat.createLinearGradient(0, 0, 0, skyline()); [0, .45, .68, .84, 1].forEach((o, r) => g.addColorStop(o, at(r, x))); flat.fillStyle = g; flat.fillRect(x, 0, 7, H) }
    for (const [[x, y, size, much], colour] of [[sun.disc, '#ffe08a'], [sun.moon, '#f7f1de']]) { flat.globalAlpha = much; flat.fillStyle = colour; flat.beginPath(); flat.arc(x, y, size, 0, 7); flat.fill() }
    flat.globalAlpha = 1
    for (const [k, row] of [[3, 5], [2, 6], [1, 7], [0, 8]]) { flat.fillStyle = at(row, W / 2); flat.beginPath(); flat.moveTo(0, H); for (let x = 0; x <= W; x += 2) flat.lineTo(x, crest(k, x)); flat.lineTo(W, H); flat.fill() }
  }
  /** More or less what is behind the text, for when the graphics card cannot tell. */
  function words() {
    const v = clamp(bottom * .3 / skyline(), .2, .8), list = []
    for (const x of [.08, .3, .55, .8]) for (const [row, y] of [[0, .08], [1, .45], [2, .68]]) if (y <= v + .1) { const j = clamp(Math.floor(place(uAt(x * W)) * TINTS), 0, TINTS - 1), i = (row * TINTS + j) * 4; list.push([tint[i], tint[i + 1], tint[i + 2]]) }
    return list
  }

  // ---- Size

  let ratio = 1
  function size() {
    const tallest = framed ? H : Math.min(H, bottom + 70), // the rest is under the sheet
       dpr = Math.min(devicePixelRatio || 1, sharp)
    canvas.style.height = tallest + 'px'; canvas.width = Math.ceil(W * dpr); canvas.height = Math.round(tallest * dpr)
    shapes = true; wake()
  }
  function lay(floorAt) {
    bottom = floorAt
    span = narrow ? clamp(bottom * .41, 160, 310) : clamp(bottom * .48, 215, 380)
    meadow = bottom - (narrow ? 12 : 18); near = narrow ? 1 : 1.35
    ground = bottom - (narrow ? bottom < 460 ? 66 : 74 : 92)
    many = clamp(W * bottom / 260000, .5, 1)
  }
  function resize(width, height, floorAt, whole = false) {
    W = width; H = height; narrow = W < 640; framed = whole
    lay(floorAt)
    ratio = Math.min(devicePixelRatio || 1, 2)
    over.width = Math.ceil(W * ratio); over.height = Math.ceil(H * ratio)
    size()
  }
  /** The sheet goes down and the land with it, in every frame of the finger. */
  function sink(floorAt) {
    if (Math.abs(floorAt - bottom) < .5) return
    lay(floorAt); shapes = true
    if (!framed && Math.min(H, bottom + 60) > canvas.offsetHeight) { canvas.style.height = H + 'px'; canvas.height = Math.round(H * Math.min(devicePixelRatio || 1, sharp)); cancelAnimationFrame(raf); raf = 0; if (!away) frame(performance.now()) } // it is painted at once: an empty canvas would be seen
    else wake()
  }

  // ---- Changes

  let stopMorph = () => {}
  const during = (ms, paint, done) => { busy++; const stop = animate(ms, t => { paint(t); wake() }, () => { busy--; done?.() }); return () => { stop(); busy-- } }
  /** Another way: its mountains grow from the ones that were there. */
  function setWay(next, { leaves, closures = [], quick = false }) {
    stopMorph()
    const first = !way, from = shown.slice(), to = ridges(next), old = { tint: tint.slice(), air: air.slice(), wind: wind.slice(), wet: wet.slice() }
    way = next; leaving = leaves; walls = closures; colours = shapes = true
    car.hold(0); km = 0
    if (first || quick || calm.matches) { shown.set(to); blend = null; wake(); return }
    blend = { t: 0, from: old }
    let live = true
    const stop = during(760, t => {
      for (let i = 0; i < COLUMNS; i++) for (let k = 0; k < 4; k++) shown[i * 4 + k] = mix(from[i * 4 + k], to[i * 4 + k], inOut(clamp(t * 1.25 - k * .08, 0, 1)))
      blend.t = clamp(t * 1.3, 0, 1); shapes = colours = true
      if (t === 1) blend = null
    }, () => { live = false })
    stopMorph = () => { if (live) { stop(); live = false; shown.set(to); blend = null } }
  }
  const setHour = seconds => { leaving = seconds; colours = true; still = false; touch(); wake() }

  return {
    setWay, setHour, resize, sink, touch, wake, here, show, cam, look, veil, during,
    get way() { return way }, get km() { return km }, get moving() { return Boolean(moving) }, get size() { return { W, H, bottom, narrow } }, get sun() { return sun }, get frame() { return heavy }, get wettest() { return wet.reduce((most, v, j) => uOf(j, TINTS) > -.05 && uOf(j, TINTS) < 1.05 ? Math.max(most, v) : most, 0) }, get skyline() { return skyline() }, get asleep() { return resting(performance.now()) },
    get skyAt() { return (x, row) => { const j = clamp(Math.floor(place(uAt(x)) * TINTS), 0, TINTS - 1), i = (row * TINTS + j) * 4; return [tint[i], tint[i + 1], tint[i + 2]] } },
    xOf: k => xOf(k / way.long), yOf: k => floor(xOf(k / way.long)), kmAt: x => clamp(uAt(x), 0, 1) * way.long, floor, crest,
    /** The van goes to a kilometre by the road. */
    goTo: (to, response = .5) => { touch(); return car.go(to / way.long, { response }) },
    putAt: to => { touch(); car.hold(to / way.long) },
    pause(value) { away = value; if (away) { cancelAnimationFrame(raf); raf = 0; clearTimeout(sleep) } else { last = 0; wake() } },
    /** While someone else drives (the physics), the pose comes from outside. fn(seconds) runs before every frame. */
    take(fn) { moving = fn ? { fn, pose: null } : null; if (!fn) { speedOf = 0; car.hold(km / way.long) } wake() },
    pass(pose, u, speed = 0) { if (moving) moving.pose = pose; speedOf = speed; km = clamp(u, 0, 1) * way.long; tell() },
    scale, uAt, unit: () => ({ xOf, high: u => high(0, u), base: base(0), ground, tall: tall(0), room: W * ROOM * cam.zx, bottom }),
    slope() { let most = 0; for (let i = Math.ceil(place(0) * COLUMNS); i < place(1) * COLUMNS - 1; i++) most = Math.max(most, Math.abs(shown[i * 4 + 4] - shown[i * 4]) * COLUMNS / WIDE); return most * span / (W * ROOM) },
    /** Where the words over the sky are, [left, top, right, bottom] or nothing, and everything that covers it. */
    write(box, all) { veil.box = box; veil.all = all; stale = true; wake() },
    /** How high the road will get between two places of the window, once everything is still. */
    roof(a, b) { const n = way.relief.length - 1; let most = 0; way.relief.forEach(([, z], i) => { const x = xOf(i / n); if (x > a - 14 && x < b + 14) most = Math.max(most, z) }); return ground - most / TOP * span },
    /** How many times taller than it is the relief looks. */
    get taller() { return way ? span / TOP / (W * ROOM / (way.long * 1000)) : 1 },
    points: (n = 160) => Array.from({ length: n + 1 }, (_, i) => { const x = xOf(i / n); return [x, floor(x)] }),
  }
}
