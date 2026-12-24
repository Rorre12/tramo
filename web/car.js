// The van of the trip, seen from the side. Measures in metres, y up, from the middle of the body.

export const RADIUS = .38
export const AXLES = [-.92, .9]          // where the wheels are along the body
export const RIDE_HEIGHT = .74           // from the ground to the middle of the body
export const HULL = [[-1.5, -.36], [1.5, -.36], [1.56, .06], [1.14, .78], [-1.42, .78], [-1.56, .5]]

const path = (pen, points, round) => {
  const at = i => points[(i + points.length) % points.length]
  pen.beginPath()
  points.forEach((p, i) => {
    const [a, b] = [at(i - 1), at(i + 1)], cut = q => { const d = Math.hypot(q[0] - p[0], q[1] - p[1]), t = Math.min(.5, round / d); return [p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t] }
    const from = cut(a), to = cut(b)
    i ? pen.lineTo(...from) : pen.moveTo(...from)
    pen.quadraticCurveTo(p[0], p[1], ...to)
  })
  pen.closePath()
}

/** pose: {x, y, angle, wheels: [{x, y, angle}, ...]} already in pixels, y down. dark goes from 0 to 1. */
export function drawCar(pen, { x, y, angle, wheels }, scale, dark) {
  pen.save()
  pen.translate(x, y); pen.rotate(angle); pen.scale(scale, -scale)
  if (dark > .02) { // the headlights open the way
    const beam = pen.createLinearGradient(1.5, 0, 6.4, -.7)
    beam.addColorStop(0, `rgb(255 240 190 / ${.62 * dark})`); beam.addColorStop(1, 'rgb(255 240 190 / 0)')
    pen.fillStyle = beam; pen.beginPath(); pen.moveTo(1.5, .1); pen.lineTo(6.4, .75); pen.lineTo(6.4, -1.5); pen.lineTo(1.5, -.18); pen.fill()
  }
  // What travels on the roof: a box, a sack and a rolled mat, tied to the rack
  pen.fillStyle = '#c98f4b'; pen.fillRect(-1.16, .9, .62, .34); pen.fillStyle = '#a8702f'; pen.fillRect(-.9, .9, .09, .34)
  pen.fillStyle = '#efe3c8'; pen.beginPath(); pen.ellipse(-.14, 1.04, .36, .19, 0, 0, 7); pen.fill()
  pen.fillStyle = '#2b7ab0'; pen.beginPath(); pen.arc(.44, 1.02, .15, 0, 7); pen.fill(); pen.fillStyle = '#8fc4e4'; pen.beginPath(); pen.arc(.44, 1.02, .06, 0, 7); pen.fill()
  pen.fillStyle = '#0c2220'; pen.fillRect(-1.3, .84, 2.02, .07); for (const post of [-1.2, -.3, .6]) pen.fillRect(post, .76, .07, .1)
  path(pen, HULL, .2)
  pen.fillStyle = '#fff'; pen.fill()
  pen.save(); pen.clip()
  pen.fillStyle = '#ffb429'; pen.fillRect(-2, -.5, 4, .36)
  pen.fillStyle = 'rgb(16 48 47 / .1)'; pen.fillRect(-2, -.5, 4, .14)
  pen.restore()
  pen.fillStyle = dark > .5 ? '#ffd98a' : '#17403d'
  path(pen, [[.72, .18], [1.36, .18], [1.04, .62], [.72, .62]], .07); pen.fill()
  for (const from of [-1.28, -.62, .04]) { path(pen, [[from, .18], [from + .54, .18], [from + .54, .62], [from, .62]], .08); pen.fill() }
  pen.fillStyle = '#fff1c4'; pen.beginPath(); pen.arc(1.46, -.06, .09, 0, 7); pen.fill()
  pen.fillStyle = '#c2412d'; pen.fillRect(-1.55, -.06, .1, .2)
  pen.restore()
  for (const wheel of wheels) {
    pen.save(); pen.translate(wheel.x, wheel.y); pen.rotate(wheel.angle); pen.scale(scale, scale)
    pen.fillStyle = '#0c2220'; pen.beginPath(); pen.arc(0, 0, RADIUS, 0, 7); pen.fill()
    pen.fillStyle = '#dfe9e6'; pen.beginPath(); pen.arc(0, 0, RADIUS * .52, 0, 7); pen.fill()
    pen.strokeStyle = '#0c2220'; pen.lineWidth = .07; pen.beginPath(); pen.moveTo(-RADIUS * .5, 0); pen.lineTo(RADIUS * .5, 0); pen.moveTo(0, -RADIUS * .5); pen.lineTo(0, RADIUS * .5); pen.stroke()
    pen.restore()
  }
}

const STEEP = .38 // from far the slopes are drawn taller than they are: the van does not have to lean that much
/** The same pose without physics: the wheels on the road. ground(x) and x in pixels. */
export function parked(ground, x, scale, turned = 0) {
  const half = (AXLES[1] - AXLES[0]) / 2 * scale, yb = ground(x - half), yf = ground(x + half)
  const angle = Math.max(-STEEP, Math.min(STEEP, Math.atan2(yf - yb, half * 2))), up = [Math.sin(angle), -Math.cos(angle)], r = RADIUS * scale
  const dx = half * Math.cos(angle), dy = half * Math.sin(angle), y = Math.min(yb + dy, yf - dy, ground(x) + 1), back = [x - dx, y - dy], front = [x + dx, y + dy]
  const middle = [(back[0] + front[0]) / 2 + up[0] * RIDE_HEIGHT * scale, (back[1] + front[1]) / 2 + up[1] * RIDE_HEIGHT * scale]
  return { x: middle[0], y: middle[1], angle, wheels: [back, front].map(p => ({ x: p[0] + up[0] * r, y: p[1] + up[1] * r, angle: turned })) }
}
