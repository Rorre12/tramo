// Rain with its real physics, at 60 pixels per metre. The millimetres of the forecast say how big the drops are
// (Marshall and Palmer, 1948), their size says how fast they fall (Atlas and others, 1973) and the wind of the
// forecast how much they lean. Only the number of drops is squeezed, so that a light rain can be seen on a phone.
const PX = 60, G = 9.8 * PX
const slope = mm => 4.1 * mm ** -.21                                    // per mm of drop
const fall = size => 9.65 - 10.3 * Math.exp(-.6 * size)                 // m/s, size in mm
const crowd = mm => Math.sqrt(slope(50) / slope(mm) * Math.exp(slope(50) - slope(mm)))
const size = mm => Math.min(5, 1 - Math.log(1 - Math.random()) / slope(mm))

/**
 * A fixed set of drops falls all over the picture, and each one is drawn only where it rains enough for it.
 * That is why the rain appears and goes with the finger, with nothing to create or delete.
 */
export function createRain(many) {
  const drops = Array.from({ length: many }, () => ({ x: Math.random(), y: Math.random() * 1.3 - .3, luck: Math.random(), near: Math.random() < .3, mm: 0, size: 1.6, v: 400 }))
  let splashes = []
  return {
    get falling() { return splashes.length > 0 },
    /** env: {W, bottom, mm(x), wind(x) in m/s to the right, floor(x)} */
    step(dt, { W, bottom, mm, wind, floor }, part = 1) {
      for (let n = drops.length * part | 0; n--;) {
        const d = drops[n]
        d.y += d.v * dt / bottom
        d.x += wind(d.x * W) * PX * dt / W
        if (d.x < -.05) d.x += 1.1; else if (d.x > 1.05) d.x -= 1.1
        const x = d.x * W, here = mm(x), y = d.y * bottom
        d.on = here > .01 && d.luck < crowd(Math.max(.15, here)) * 1.15
        const end = d.near ? bottom - 6 : floor(x) + 3 + d.luck * 30
        if (y < end) continue
        if (d.on && d.v > 0 && Math.random() < .3) for (let i = 0; i < 3; i++) { // a splash: 2 m/s, 68 degrees from the ground
          const a = (67.9 + (Math.random() - .5) * 24) * Math.PI / 180, side = Math.random() < .5 ? -1 : 1, v = (2.08 + (Math.random() - .5) * .5) * PX * .8
          splashes.push({ x, y: end, vx: Math.cos(a) * v * side, vy: -Math.sin(a) * v, life: .3 })
        }
        d.x = Math.random() * 1.1 - .05; d.y = -Math.random() * .25; d.luck = Math.random(); d.near = Math.random() < .3
        const next = mm(d.x * W)
        d.size = size(Math.max(.4, next)); d.v = fall(d.size) * PX * (d.near ? 1.15 : .92)
      }
      splashes = splashes.filter(s => { s.x += s.vx * dt; s.y += s.vy * dt; s.vy += G * dt; s.life -= dt; return s.life > 0 }).slice(-90)
    },
    draw(pen, { W, bottom, wind }, part = 1) {
      const some = drops.length * part
      pen.lineCap = 'round'
      for (const [near, width, alpha] of [[false, 1, .42], [true, 1.6, .62]]) {
        pen.lineWidth = width; pen.strokeStyle = `rgb(233 244 248 / ${alpha})`
        pen.beginPath()
        for (let n = 0; n < some; n++) {
          const d = drops[n]
          if (!d.on || d.near !== near) continue
          const x = d.x * W, y = d.y * bottom, long = d.v / 30 * (near ? 1.3 : 1) // what a camera sees in a thirtieth of a second
          if (x < 2 || x > W - 2) continue // half a drop on the edge looks like dirt
          pen.moveTo(x, y); pen.lineTo(x - wind(x) * PX / 30, y - long)
        }
        pen.stroke()
      }
      if (!splashes.length) return
      pen.lineWidth = 1.7; pen.strokeStyle = 'rgb(233 244 248 / .7)'; pen.beginPath()
      for (const s of splashes) { pen.moveTo(s.x, s.y); pen.lineTo(s.x, s.y + .01) }
      pen.stroke()
    },
  }
}
