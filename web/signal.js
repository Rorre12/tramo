// Where nobody guarantees signal along the way: a thin rail for each company, from the start to the destination.
import { el } from './common.js'
import { t } from './words.js'

const NAMES = { telcel: 'Telcel', altan: 'Altán (Bait)', att: 'AT&T' }
const longest = gaps => gaps.reduce((a, b) => b[1] - b[0] > a[1] - a[0] ? b : a, [0, 0])
const kms = ([a, b]) => t`del km ${Math.round(a)} al ${Math.round(b)}`

const share = (way, gaps) => Math.round((1 - gaps.reduce((sum, [a, b]) => sum + b - a, 0) / way.relief.at(-1)[0]) * 100)

/** One line for who drives with the largest company. */
export const signalText = way => way.signal.telcel.length ? t`Telcel la garantiza en ${share(way, way.signal.telcel)} % del camino` : t`Telcel la garantiza en todo el camino`
export function gapText(way) {
  const gap = longest(way.signal.telcel)
  return gap[1] ? t`Con Telcel, el tramo más largo sin garantía va ${kms(gap)}.` : ''
}
export function signalRails(way) {
  const all = way.relief.at(-1)[0]
  return [el('ul', { class: 'rails' }, ...Object.entries(way.signal).map(([company, gaps]) => {
    const gap = longest(gaps)
    return el('li', {}, el('b', {}, NAMES[company]), el('span', {}, `${share(way, gaps)} %`),
      el('span', { class: 'line', role: 'img', 'aria-label': gap[1] ? t`El tramo más largo sin garantía va ${kms(gap)}.` : t`Con garantía en todo el camino.` },
        ...gaps.map(([a, b]) => el('i', { style: `left:${(a / all * 100).toFixed(2)}%;width:${((b - a) / all * 100).toFixed(2)}%` }))))
  })), el('p', { class: 'ends', 'aria-hidden': 'true' }, el('span', {}, way.stops[0].name), el('span', {}, `km ${Math.round(all)}`)),
  el('p', {}, gapText(way)), el('p', { class: 'soft' }, el('i', { class: 'gap' }), t`Sin garantía de 4G. Puede haber señal o no: baja lo que necesites antes. Fuente: CRT, Mapa de Conectividad, 2.º trimestre de 2026.`)]
}
