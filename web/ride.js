// The trip on wheels, with a real physics engine (Planck, the JavaScript version of Box2D): a van with springs climbs
// the relief of the road with its own motor. It brakes before a closure, and it could get stuck or tip over.
import { AXLES, HULL, RADIUS, RIDE_HEIGHT } from './car.js'
import { clamp, inOut, mix } from './motion.js'

const STEP = 1 / 60, TORQUE = 15, GRIP = 1.25

/**
 * points: the road in metres, y up. stop: where it has to stay, in metres along x.
 * draw({x, y, angle, wheels}) runs every frame. Resolves with 'there', 'stuck' or 'left'.
 */
export async function drive(options) {
  const { points, from, stop, speed, draw, signal, next = requestAnimationFrame } = options
  const { Box, Chain, Circle, Polygon, World, WheelJoint } = await import('./vendor/planck/planck.mjs')
  if (signal.aborted) return 'left'
  const world = new World({ gravity: { x: 0, y: -10 } })
  world.createBody().createFixture({ shape: new Chain(points.map(([x, y]) => ({ x, y }))), friction: GRIP })
  const at = x => {
    let low = 0, high = points.length - 1
    while (high - low > 1) { const half = (low + high) >> 1; points[half][0] <= x ? low = half : high = half }
    const [a, b] = [points[low], points[high]]
    return a[1] + (b[1] - a[1]) * (x - a[0]) / (b[0] - a[0] || 1)
  }
  const lean = Math.atan2(at(from + AXLES[1]) - at(from + AXLES[0]), AXLES[1] - AXLES[0]), cos = Math.cos(lean), sin = Math.sin(lean)
  const place = (dx, dy) => ({ x: from + dx * cos - dy * sin, y: at(from) + dx * sin + dy * cos })
  const body = world.createBody({ type: 'dynamic', position: place(0, RIDE_HEIGHT), angle: lean })
  body.createFixture({ shape: new Polygon(HULL.map(([x, y]) => ({ x, y }))), density: .45, friction: .2 })
  body.createFixture({ shape: new Box(1.3, .1, { x: 0, y: -.34 }), density: 3.4, friction: .2 }) // the weight is below, as in a real van
  const wheels = AXLES.map(dx => {
    const wheel = world.createBody({ type: 'dynamic', position: place(dx, RADIUS + .01), angularDamping: .4 })
    wheel.createFixture({ shape: new Circle(RADIUS), density: 1.6, friction: GRIP })
    const joint = world.createJoint(new WheelJoint({ enableMotor: true, maxMotorTorque: TORQUE, motorSpeed: 0, frequencyHz: 3.4, dampingRatio: .55 },
      body, wheel, wheel.getPosition(), { x: -sin, y: cos }))
    return { wheel, joint }
  })
  const read = () => { const p = body.getPosition(); return { x: p.x, y: p.y, angle: body.getAngle(), wheels: wheels.map(({ wheel }) => { const w = wheel.getPosition(); return { x: w.x, y: w.y, angle: wheel.getAngle() } }) } }
  const between = (a, b, t) => ({ x: a.x + (b.x - a.x) * t, y: a.y + (b.y - a.y) * t, angle: a.angle + (b.angle - a.angle) * t })
  let before = read(), now = before, left = 0, last = null, slow = 0, rest = 0, wanted = 0
  return new Promise(done => {
    const frame = time => {
      if (signal.aborted) return done('left')
      left += Math.min(.1, Math.max(0, time - (last ?? time)) / 1000); last = time
      while (left >= STEP) {
        // It lifts the foot before arriving: the distance to brake grows with the square of the speed, and downhill.
        const v = body.getLinearVelocity(), ahead = stop - now.x, downhill = Math.max(0, (at(now.x) - at(Math.min(stop, now.x + 4))) / 4)
        const most = ahead <= .12 ? 0 : Math.min(speed, Math.sqrt(2 * 2.4 * (1 - Math.min(.7, downhill)) * ahead))
        wanted = most > wanted ? Math.min(most, wanted + 5 * STEP) : most
        for (const { joint } of wheels) joint.setMotorSpeed(-wanted / RADIUS)
        world.step(STEP, 8, 3)
        before = now; now = read(); left -= STEP
        const moving = Math.hypot(v.x, v.y)
        slow = moving < .12 ? slow + STEP : 0
        rest = ahead < 1 && moving < .1 ? rest + STEP : 0
        if (rest > .3) { draw(now, v.x); return done('there') }
        if (slow > 1.5 || Math.abs(now.angle) > 1.75) { draw(now, v.x); return done('stuck') }
      }
      const t = left / STEP
      draw({ ...between(before, now, t), wheels: now.wheels.map((w, i) => between(before.wheels[i], w, t)) }, body.getLinearVelocity().x)
      next(frame)
    }
    next(frame)
  })
}

/** The road as the physics needs it: metres, y up, from a little before the start to a little after the end. */
export function track({ high, tall, room }, scale) {
  const from = -.05, to = 1.05, step = .24 * scale / room, points = []
  for (let u = from; u <= to; u += step) points.push([u * room / scale, high(u) * tall / scale])
  return points
}
/** How much to come closer: the slopes that are drawn have to be slopes that a van can climb, and the mountains should not shrink. */
export function closeUp(steep, narrow = true) {
  const zx = clamp(steep * 1.2 / .6, 1.5, narrow ? 7 : 6)
  return { zx, zy: Math.min(1.2, .6 * zx / steep) }
}
export const pace = metres => clamp(metres / 13, 3.4, 8)

/** The camera goes down to the van, follows it along the road and comes back. */
export async function tour({ scene, stop, signal }) {
  const { cam } = scene, long = scene.way.long, end = stop / long, start = scene.km / long > end - .03 ? 0 : scene.km / long
  const near = closeUp(scene.slope(), scene.size.narrow)
  let close = 0, aim = 1, u = start, lag = start, lift = 0, first = true
  scene.pass(null, start)
  scene.take(dt => { // the camera, before every frame
    close = clamp(close + (aim ? dt : -dt) / .85, 0, 1)
    const t = inOut(close)
    cam.zx = mix(1, near.zx, t); cam.zy = mix(1, near.zy, t)
    lag = first ? u : mix(lag, u, 1 - Math.exp(-dt / .22)); first = false
    cam.u = mix(.5, lag + .11 / near.zx, t)
    const { high, tall, ground, bottom } = scene.unit(), wanted = clamp(bottom * .66 - (ground - high(lag) * tall), -26, 150)
    lift = mix(lift, wanted, 1 - Math.exp(-dt / .3)); cam.dy = lift * t
  })
  const until = test => new Promise(done => { const look = () => test() || signal.aborted ? done() : requestAnimationFrame(look); look() })
  await until(() => close === 1)
  let how = 'left'
  if (!signal.aborted) {
    const unit = scene.unit(), scale = scene.scale(), metres = unit.room / scale, points = track(unit, scale)
    const toScreen = p => { const { xOf, base } = scene.unit(); return { x: xOf(p.x / metres), y: base - p.y * scale, angle: -p.angle } }
    const speed = pace(metres * (end - start))
    how = await drive({ points, from: start * metres, stop: end * metres - 1.7, speed, signal, draw: (pose, v) => { u = pose.x / metres; scene.pass({ ...toScreen(pose), wheels: pose.wheels.map(toScreen) }, u, v) } }).catch(error => { console.warn('ride', error); return 'stuck' })
    if (how === 'stuck') { // the road is drawn, not built: if the van cannot go on, it goes by rail
      const began = u, time = Math.max(.6, (end - began) * metres / speed)
      for (let t = 0, last = performance.now(); t < 1 && !signal.aborted;) { await new Promise(requestAnimationFrame); const now = performance.now(); t = Math.min(1, t + (now - last) / 1000 / time); last = now; u = mix(began, end, inOut(t)); scene.pass(null, u, speed) }
      how = signal.aborted ? 'left' : 'there'
    }
  }
  if (how === 'there') await new Promise(done => setTimeout(done, 900))
  if (scene.km / long > end - .06) scene.pass(null, Math.min(u, end))
  aim = 0
  await until(() => close === 0)
  Object.assign(cam, { zx: 1, zy: 1, u: .5, dy: 0 })
  scene.take(null)
  return how
}
