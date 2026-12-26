// A trip to pass on: a picture that says what happened, who says it and until when, and a code to see it live.
// It never says "open" nor "no notices": a picture goes from chat to chat for days, and that would grow old badly.
import { STATE, dot, duration, hour, number, shortDay, startName, when } from './common.js'
import { qr, squares } from './qr.js'
import { css, tones } from './sky.js'
import { sunAt } from './way.js'
import { heard, rest, t } from './words.js'

const W = 1080, H = 1350, SIDE = 72
const FONT = 'Gabarito, system-ui, sans-serif'
const LOOK = { closed: ['#a8402b', '#fff'], open: ['#0f6b54', '#fff'] } // the others go in yellow

/** The address that anybody can open: the public one, if there is one. */
export const addressOf = (board, trip) => new URL('a/' + trip.id, board.address ? board.address + '/' : document.baseURI).href
export const isLocal = address => /^https?:\/\/(localhost|127\.|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/.test(address)

/** Nobody says until when a road is closed, and a picture must not make it up. */
const still = event => event.state === 'open' ? '' : event.expired ? t`Nadie ha confirmado que terminó.` : event.status === 'closed' ? t`Sin hora de reapertura.` : t`Nadie ha dicho cuándo termina.`
/** What the message says. Without a notice it only invites to look. */
export function shareText({ board, trip, event }) {
  const link = addressOf(board, trip)
  if (!event) return t`De ${startName(trip)} a ${trip.name}: míralo antes de salir. ${link}`
  return t`${STATE[event.state]}: ${heard(event.where)}. Lo dice ${heard(event.source)}, ${dot(when(event.published_at, board.now))} ${still(event)} Míralo al momento: ${link}`
}
export const leavingText = ({ board, trip, way, leaving }) =>
  t`Salgo de ${startName(trip)} a ${trip.name} a las ${hour(leaving)} Si no hay contratiempos llego cerca de las ${hour(leaving + way.minutes * 60)} Mi camino: ${addressOf(board, trip)}`

/** Text in lines that fit. The last one ends with dots if there is more. */
function lines(pen, text, wide, most) {
  const found = ['']
  for (const word of text.split(/\s+/)) { const next = `${found.at(-1)} ${word}`.trim(); pen.measureText(next).width <= wide || !found.at(-1) ? found[found.length - 1] = next : found.push(word) }
  if (found.length > most) { found.length = most; let last = found[most - 1]; while (pen.measureText(last + '…').width > wide) last = last.replace(/\s*\S+$/, ''); found[most - 1] = last + '…' }
  return found
}
export async function drawCard(canvas, { board, trip, way, leaving, event }) {
  await Promise.all(['700 60px Gabarito', '500 40px Gabarito'].map(font => document.fonts.load(font))).catch(() => {})
  canvas.width = W; canvas.height = H
  const pen = canvas.getContext('2d'), link = addressOf(board, trip), foot = 1010
  const write = (text, x, y, size, weight = 500, color = '#fff', { wide = W - SIDE * 2, most = 1, gap = 1.2 } = {}) => {
    pen.font = `${weight} ${size}px ${FONT}`; pen.fillStyle = color
    const rows = lines(pen, text, wide, most)
    rows.forEach((row, i) => pen.fillText(row, x, y + i * size * gap))
    return y + rows.length * size * gap
  }
  pen.textBaseline = 'top'
  // The sky of the hour and the real relief of the way
  const c = tones(sunAt(leaving)), sky = pen.createLinearGradient(0, 0, 0, foot)
  for (const i of [0, 1, 2, 3, 4]) sky.addColorStop(i / 4, css(c[i]))
  pen.fillStyle = sky; pen.fillRect(0, 0, W, foot)
  const top = Math.max(...way.relief.map(r => r[1]), 1200), base = event ? 1010 : 1000, tall = event ? 240 : 420
  for (const [row, k, up] of [[6, .8, 90], [7, .9, 40], [8, 1, 0]]) {
    pen.beginPath(); pen.moveTo(0, foot)
    way.relief.forEach(([, z], i, all) => pen.lineTo(i / (all.length - 1) * W, base - up - 40 - z / top * tall * k * (row === 8 ? 1 : .7 + .3 * Math.sin(i / 9 + row))))
    pen.lineTo(W, foot); pen.closePath(); pen.fillStyle = css(c[row]); pen.fill()
  }
  const shade = pen.createLinearGradient(0, 0, 0, foot); shade.addColorStop(0, '#06211fd9'); shade.addColorStop(event ? .8 : .45, '#06211fb3'); shade.addColorStop(1, '#06211f00')
  pen.fillStyle = shade; pen.fillRect(0, 0, W, foot)

  let y = write(t`De ${startName(trip)} a`, SIDE, 70, 44, 500, '#ffffffe0')
  let size = 116; pen.font = `700 ${size}px ${FONT}`
  while (pen.measureText(trip.name).width > W - SIDE * 2 && size > 62) pen.font = `700 ${size -= 4}px ${FONT}`
  y = write(trip.name, SIDE, y - 4, size, 700) + 26
  if (event) {
    const [paper, ink] = LOOK[event.state] ?? ['#ffb429', '#10302f'], words = STATE[event.state]
    pen.font = `700 58px ${FONT}`
    const wide = Math.min(W - SIDE * 2, pen.measureText(words).width + 76)
    pen.fillStyle = paper; pen.beginPath(); pen.roundRect(SIDE, y, wide, 104, 52); pen.fill()
    write(words, SIDE + 38, y + 20, 58, 700, ink, { wide }); y += 134
    y = write(heard(event.where), SIDE, y, 46, 700, '#fff', { most: 2 }) + 8
    y = write(rest(event.text), SIDE, y, 38, 500, '#fff', { most: 3, gap: 1.28 }) + 16
    const other = trip.ways.find(w => w.kind === 'detour'), far = event.reach?.paved.places
    if (other && y < 730) y = write(t`Hay otro camino en el mapa: ${heard(other.name)[0].toLowerCase() + heard(other.name).slice(1)}, ${duration(other.minutes)}. No sabemos cómo está hoy.`, SIDE, y, 38, 500, '#ffd584', { most: 2, gap: 1.28 }) + 8
    if (far && y < 790) y = write(far === 1 ? t`Una localidad queda más lejos de todo.` : t`${number(far)} localidades quedan más lejos de todo.`, SIDE, y, 38, 500, '#ffd584') + 8
    write(t`Lo dice ${heard(event.source)}, ${when(event.published_at, board.now)}`, SIDE, Math.max(y + 6, 850), 36, 500)
    write(still(event), SIDE, Math.max(y + 54, 900), 56, 700)
  } else {
    y = write(t`Míralo antes de salir`, SIDE, y, 62, 700, '#ffd584')
    write(t`Los avisos con su fuente, la lluvia a la hora en que pasas y los otros caminos.`, SIDE, y + 14, 42, 500, '#fff', { most: 3, gap: 1.3 })
  }
  // The code, on white so that any camera reads it
  pen.fillStyle = '#fff'; pen.fillRect(0, foot, W, H - foot)
  const grid = qr(link), side = 252, step = side / grid.length
  pen.save(); pen.translate(SIDE, foot + (H - foot - side) / 2); pen.scale(step, step); pen.fillStyle = '#10302f'; pen.fill(new Path2D(squares(grid))); pen.restore()
  const x = SIDE + side + 52, wide = W - x - SIDE
  y = write(t`Míralo al momento`, x, foot + 52, 50, 700, '#10302f', { wide })
  y = write(t`Apunta la cámara al código. Esta imagen no se actualiza.`, x, y + 6, 34, 500, '#48625f', { wide, most: 2, gap: 1.26 })
  write(t`Tramo. No es un sitio oficial. Imagen del ${dot(`${shortDay(board.now)}, ${hour(board.now)}`)}`, x, y + 14, 28, 500, '#48625f', { wide, most: 2 })
  return new Promise((done, failed) => canvas.toBlob(blob => blob ? done(blob) : failed(new Error('no picture')), 'image/png'))
}
