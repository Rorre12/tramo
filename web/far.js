// Who is left far when a road closes: the same words and the same bars in the notice and on the map.
import { el, number, people } from './common.js'
import { t } from './words.js'

const places = n => n === 1 ? t`una localidad` : t`${number(n)} localidades`
const watch = new IntersectionObserver(seen => { for (const s of seen) if (s.isIntersecting) { s.target.classList.add('seen'); watch.unobserve(s.target) } }, { threshold: .4 })

/** What the calculation says, in sentences. `still`: the notice expired and nobody has said that it is over. */
export function farText(reach, still) {
  const { paved, any, alone } = reach, start = still ? t`Si sigue cerrada, por pavimento` : t`Por pavimento,`
  return [
    paved.places ? `${start} ` + (paved.places === 1 ? t`${places(1)} (${people(paved.people)}) queda 20 minutos o más lejos de su pueblo grande.` : t`${places(paved.places)} (${people(paved.people)}) quedan 20 minutos o más lejos de su pueblo grande.`) : null,
    any.places ? any.places === 1 ? t`Contando las terracerías del mapa, es ${places(1)}.` : t`Contando las terracerías del mapa, son ${places(any.places)}.` : t`Con las terracerías del mapa ninguna queda tan lejos, pero no sabemos si hoy se puede pasar.`,
    alone.places ? t`${people(alone.people)} (${alone.names.slice(0, 3).join(', ')}${alone.places > 3 ? t` y más` : ''}) no tienen ningún otro camino en el mapa de INEGI.` : null,
  ].filter(Boolean)
}
export const FAR_NOTE = t`Pueblo grande: 10,000 habitantes o más. Es un cálculo con el mapa de INEGI y el censo de 2020, no un reporte de comunidades incomunicadas.`

/** Each town with its minutes before and after, all on the same scale. The bar runs when it is seen. */
export function farRows(towns) {
  const most = Math.max(...towns.flatMap(town => [town.before * 1.5, town.after ?? 0]))
  const list = el('ul', { class: 'far' }, ...towns.map((town, i) => el('li', { class: town.after == null ? 'cut' : '', style: `--a:${(town.before / most).toFixed(3)};--b:${((town.after ?? most) / most).toFixed(3)};--i:${i}` },
    el('b', {}, town.name), el('span', {}, town.after == null ? t`${town.before} min, y sin otro camino` : t`de ${town.before} a ${town.after} min`), el('span', { class: 'rail', 'aria-hidden': 'true' }, el('i', { class: 'run' }), el('i', { class: 'from' }), el('i', { class: 'to' })))))
  watch.observe(list)
  return list
}
