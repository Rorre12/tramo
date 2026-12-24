// Two tastes that stay in this phone: the theme and the language.
import { el, icon, shape } from './common.js'
import { calm } from './motion.js'
import { css, tones } from './sky.js'
import { english, t } from './words.js'

const root = document.documentElement
const HILL = 'M0 24L9 14L14 18L24 7L32 16L37 12L48 22V30H0Z', ROAD = 'M0 24L9 14L14 18L24 7L32 16L37 12L48 22'
const DAY = tones({ height: 24, morning: true }), NIGHT = tones({ height: -14, morning: false })
const THEMES = [['auto', () => t`Automático`], ['light', () => t`Claro`], ['dark', () => t`Oscuro`]]

/** The same mountain by day, by night, or half and half. */
function view(kind) {
  const half = (c, clip) => shape('g', { 'clip-path': clip }, ...[[0, 10], [2, 8], [4, 12]].reduce(([all, y], [row, tall]) => [[...all, shape('rect', { y, width: 48, height: tall + 1, fill: css(c[row]) })], y + tall], [[], 0])[0],
    c === DAY ? shape('circle', { cx: 11, cy: 7, r: 3.4, fill: '#ffd35c' }) : shape('path', { d: 'M39 3.500a4 4 0 1 0 4 5.500a3.300 3.300 0 0 1-4-5.500Z', fill: '#f7f1de' }), shape('path', { d: HILL, fill: css(c[9]) }))
  const parts = kind === 'auto' ? [half(DAY, 'polygon(0 0, 58% 0, 42% 100%, 0 100%)'), half(NIGHT, 'polygon(58% 0, 100% 0, 100% 100%, 42% 100%)')] : [half(kind === 'dark' ? NIGHT : DAY, 'none')]
  return shape('svg', { viewBox: '0 0 48 30', 'aria-hidden': 'true' }, ...parts, shape('path', { d: ROAD, fill: 'none', stroke: '#ffb429', 'stroke-width': 2, 'stroke-linejoin': 'round' }))
}

/** The theme changes like a day that opens, or closes, from the button that was touched. */
function turn(store, value, button) {
  store.write('theme', value)
  const change = () => root.dispatchEvent(new Event('retheme')), night = matchMedia('(prefers-color-scheme: dark)').matches
  if (calm.matches || !document.startViewTransition || root.dataset.theme === (value === 'auto' ? night ? 'dark' : 'light' : value)) return change()
  const box = button.getBoundingClientRect(), x = box.left + box.width / 2, y = box.top + box.height / 2, far = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y))
  root.classList.add('turning')
  const going = document.startViewTransition(change)
  going.ready.then(() => root.animate({ clipPath: [`circle(0 at ${x}px ${y}px)`, `circle(${far}px at ${x}px ${y}px)`] }, { duration: 620, easing: 'cubic-bezier(.4, 0, .2, 1)', pseudoElement: '::view-transition-new(root)' })).catch(() => {})
  going.finished.finally(() => root.classList.remove('turning'))
}
/** The page starts again in the other language, in the same trip. */
const speak = store => { store.write('lang', english ? 'es' : 'en'); location.reload() }

/** The way out for whoever does not read this language: it says so in the other one. */
export const speakButton = (store, first = () => Promise.resolve()) =>
  el('button', { type: 'button', class: 'pill speak', lang: english ? 'es' : 'en', onclick: () => first().then(() => speak(store)) }, icon('language', 18), english ? 'Español' : 'English')

export function tastes(store) {
  const chosen = () => { const kept = store.read('theme', 'auto'); return THEMES.some(([key]) => key === kept) ? kept : 'auto' }
  const buttons = THEMES.map(([key, name]) => el('button', { type: 'button', role: 'radio', 'aria-checked': String(key === chosen()), 'data-key': key, onclick: e => { turn(store, key, e.currentTarget); buttons.forEach(b => b.setAttribute('aria-checked', String(b.dataset.key === key))) } }, view(key), name()))
  return el('div', { class: 'tastes' }, el('div', { class: 'themes', role: 'radiogroup', 'aria-label': t`Apariencia` }, ...buttons), speakButton(store))
}
