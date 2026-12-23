// Who is left far when a road closes: the same words and the same bars in the notice and on the map.
import { el, number, people } from './common.js'

const places = n => n === 1 ? 'una localidad' : `${number(n)} localidades`
const watch = new IntersectionObserver(seen => { for (const s of seen) if (s.isIntersecting) { s.target.classList.add('seen'); watch.unobserve(s.target) } }, { threshold: .4 })

/** What the calculation says, in sentences. `still`: the notice expired and nobody has said that it is over. */
export function farText(reach, still) {
  const { paved, any, alone } = reach, start = still ? 'Si sigue cerrada, por pavimento ' : 'Por pavimento, '
  return [
    paved.places ? `${start}${places(paved.places)} (${people(paved.people)}) ${paved.places === 1 ? 'queda' : 'quedan'} 20 minutos o más lejos de su pueblo grande.` : null,
    any.places ? `${paved.places ? 'Contando' : 'Contando también'} las terracerías del mapa, ${any.places === 1 ? 'es' : 'son'} ${places(any.places)}.` : 'Con las terracerías del mapa ninguna queda tan lejos, pero no sabemos si hoy se puede pasar.',
    alone.places ? `${people(alone.people)} (${alone.names.slice(0, 3).join(', ')}${alone.places > 3 ? ' y más' : ''}) no tienen ningún otro camino en el mapa de INEGI.` : null,
  ].filter(Boolean)
}
export const FAR_NOTE = 'Pueblo grande: 10,000 habitantes o más. Es un cálculo con el mapa de INEGI y el censo de 2020, no un reporte de comunidades incomunicadas.'

/** Each town with its minutes before and after, all on the same scale. The bar runs when it is seen. */
export function farRows(towns) {
  const most = Math.max(...towns.flatMap(t => [t.before * 1.5, t.after ?? 0]))
  const list = el('ul', { class: 'far' }, ...towns.map((t, i) => el('li', { class: t.after == null ? 'cut' : '', style: `--a:${(t.before / most).toFixed(3)};--b:${((t.after ?? most) / most).toFixed(3)};--i:${i}` },
    el('b', {}, t.name), el('span', {}, t.after == null ? `${t.before} min, y sin otro camino` : `de ${t.before} a ${t.after} min`), el('span', { class: 'rail', 'aria-hidden': 'true' }, el('i', { class: 'run' }), el('i', { class: 'from' }), el('i', { class: 'to' })))))
  watch.observe(list)
  return list
}
