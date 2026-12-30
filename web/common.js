// Shared by the page and the editor panel: icons, words, hours and how to ask the server.
import { english, t } from './words.js'

const ICONS = { // Lucide, ISC licence
  closed: '<circle cx="12" cy="12" r="10"/><path d="m4.9 4.9 14.2 14.2"/>',
  one_lane: '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4"/><path d="M12 17h.01"/>',
  caution: '<circle cx="12" cy="12" r="10"/><path d="M12 8v4"/><path d="M12 16h.01"/>',
  unconfirmed: '<circle cx="12" cy="12" r="10"/><path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3"/><path d="M12 17h.01"/>',
  open: '<circle cx="12" cy="12" r="10"/><path d="m9 12 2 2 4-4"/>',
  none: '<circle cx="12" cy="12" r="10"/><path d="M8 12h8"/>',
  rain: '<path d="M4 14.899A7 7 0 1 1 15.71 8h1.79a4.5 4.5 0 0 1 2.5 8.242"/><path d="M16 14v6"/><path d="M8 14v6"/><path d="M12 16v6"/>',
  drizzle: '<path d="M4 14.899A7 7 0 1 1 15.71 8h1.79a4.5 4.5 0 0 1 2.5 8.242"/><path d="M8 19v1"/><path d="M8 14v1"/><path d="M16 19v1"/><path d="M16 14v1"/><path d="M12 21v1"/><path d="M12 16v1"/>',
  cloud: '<path d="M17.5 19H9a7 7 0 1 1 6.71-9h1.79a4.5 4.5 0 1 1 0 9Z"/>',
  partly: '<path d="M12 2v2"/><path d="m4.93 4.93 1.41 1.41"/><path d="M20 12h2"/><path d="m19.07 4.93-1.41 1.41"/><path d="M15.947 12.65a4 4 0 0 0-5.925-4.128"/><path d="M13 22H7a5 5 0 1 1 4.9-6H13a3 3 0 0 1 0 6Z"/>',
  offline: '<path d="M12 20h.01"/><path d="M8.5 16.429a5 5 0 0 1 7 0"/><path d="M5 12.859a10 10 0 0 1 5.17-2.69"/><path d="M19 12.859a10 10 0 0 0-2.007-1.523"/><path d="M2 8.82a15 15 0 0 1 4.177-2.643"/><path d="M22 8.82a15 15 0 0 0-11.288-3.764"/><path d="m2 2 20 20"/>',
  veiled: '<path d="M13 16a3 3 0 0 1 0 6H7a5 5 0 1 1 4.9-6z"/><path d="M18.376 14.512a6 6 0 0 0 3.461-4.127c.148-.625-.659-.97-1.248-.714a4 4 0 0 1-5.259-5.26c.255-.589-.09-1.395-.716-1.248a6 6 0 0 0-4.594 5.36"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2"/><path d="M12 20v2"/><path d="m4.93 4.93 1.41 1.41"/><path d="m17.66 17.66 1.41 1.41"/><path d="M2 12h2"/><path d="M20 12h2"/><path d="m6.34 17.66-1.41 1.41"/><path d="m19.07 4.93-1.41 1.41"/>',
  moon: '<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/>',
  front: '<path d="M12.8 19.6A2 2 0 1 0 14 16H2"/><path d="M17.5 8a2.5 2.5 0 1 1 2 4H2"/><path d="M9.8 4.4A2 2 0 1 1 11 8H2"/>',
  water: '<path d="M2 6c.6.5 1.2 1 2.5 1C7 7 7 5 9.5 5c2.6 0 2.4 2 5 2 2.5 0 2.500-2 5-2 1.3 0 1.9.5 2.500 1"/><path d="M2 12c.6.5 1.2 1 2.5 1 2.5 0 2.5-2 5-2 2.6 0 2.4 2 5 2 2.5 0 2.5-2 5-2 1.3 0 1.9.5 2.5 1"/><path d="M2 18c.6.5 1.2 1 2.5 1 2.5 0 2.5-2 5-2 2.6 0 2.4 2 5 2 2.5 0 2.5-2 5-2 1.3 0 1.9.5 2.5 1"/>',
  said: '<path d="M7.9 20A9 9 0 1 0 4 16.1L2 22Z"/>',
  people: '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><path d="M16 3.128a4 4 0 0 1 0 7.744"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><circle cx="9" cy="7" r="4"/>',
  out: '<path d="M15 3h6v6"/><path d="M10 14 21 3"/><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>',
  send: '<path d="m22 2-7 20-4-9-9-4Z"/><path d="M22 2 11 13"/>',
  bell: '<path d="M10.268 21a2 2 0 0 0 3.464 0"/><path d="M3.262 15.326A1 1 0 0 0 4 17h16a1 1 0 0 0 .74-1.673C19.41 13.956 18 12.499 18 8A6 6 0 0 0 6 8c0 4.499-1.411 5.956-2.738 7.326"/>',
  play: '<path d="M6 4.500v15a1 1 0 0 0 1.520.85l12.300-7.500a1 1 0 0 0 0-1.700L7.520 3.650A1 1 0 0 0 6 4.500Z"/>',
  stop: '<rect width="14" height="14" x="5" y="5" rx="2"/>',
  start: '<circle cx="12" cy="12" r="3.2"/><circle cx="12" cy="12" r="8.5"/>', turn: '<path d="m16 3 4 4-4 4"/><path d="M20 7H4"/><path d="m8 21-4-4 4-4"/><path d="M4 17h16"/>',
  left: '<path d="m15 18-6-6 6-6"/>', right: '<path d="m9 18 6-6-6-6"/>', down: '<path d="m6 9 6 6 6-6"/>',
  back: '<path d="m12 19-7-7 7-7"/><path d="M19 12H5"/>',
  peak: '<path d="m8 3 4 8 5-5 5 15H2L8 3z"/>',
  close: '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
  layers: '<path d="M12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83z"/><path d="M2 12a1 1 0 0 0 .58.91l8.600 3.910a2 2 0 0 0 1.650 0l8.580-3.900A1 1 0 0 0 22 12"/><path d="M2 17a1 1 0 0 0 .58.91l8.600 3.910a2 2 0 0 0 1.650 0l8.580-3.900A1 1 0 0 0 22 17"/>',
  plus: '<path d="M5 12h14"/><path d="M12 5v14"/>', minus: '<path d="M5 12h14"/>',
  map: '<path d="M14.106 5.553a2 2 0 0 0 1.788 0l3.659-1.830A1 1 0 0 1 21 4.619v12.764a1 1 0 0 1-.553.894l-4.553 2.277a2 2 0 0 1-1.788 0l-4.212-2.106a2 2 0 0 0-1.788 0l-3.659 1.830A1 1 0 0 1 3 19.381V6.618a1 1 0 0 1 .553-.894l4.553-2.277a2 2 0 0 1 1.788 0z"/><path d="M15 5.764v15"/><path d="M9 3.236v15"/>',
  search: '<path d="m21 21-4.340-4.340"/><circle cx="11" cy="11" r="8"/>',
  pin: '<path d="M20 10c0 4.993-5.539 10.193-7.399 11.799a1 1 0 0 1-1.202 0C9.539 20.193 4 14.993 4 10a8 8 0 0 1 16 0"/><circle cx="12" cy="10" r="3"/>',
  keep: '<path d="m19 21-7-4-7 4V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v16z"/>',
  sign: '<path d="M12 13v8"/><path d="M12 3v3"/><path d="M18 6a2 2 0 0 1 1.387.56l2.307 2.220a1 1 0 0 1 0 1.440l-2.307 2.220A2 2 0 0 1 18 13H6a2 2 0 0 1-1.387-.56l-2.306-2.220a1 1 0 0 1 0-1.440l2.306-2.220A2 2 0 0 1 6 6z"/>',
  no_way: '<circle cx="6" cy="19" r="3"/><path d="M9 19h8.500c.4 0 .9-.1 1.300-.2"/><path d="M5.200 5.200A3.500 3.530 0 0 0 6.500 12H12"/><path d="m2 2 20 20"/><path d="M21 15.300a3.500 3.500 0 0 0-3.300-3.300"/><path d="M15 5h-4.300"/><circle cx="18" cy="5" r="3"/>',
  language: '<path d="m5 8 6 6"/><path d="m4 14 6-6 2-3"/><path d="M2 5h12"/><path d="M7 2h1"/><path d="m22 22-5-10-5 10"/><path d="M14 18h6"/>',
  flag: '<path d="M4 22V4"/><path d="M4 4h13l-2.500 4.500L17 13H4"/>',
  rewind: '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/><path d="M12 7v5l4 2"/>',
  clock: '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
  satellite: '<path d="m13.500 6.500-3.148-3.148a1.205 1.205 0 0 0-1.704 0L6.352 5.648a1.205 1.205 0 0 0 0 1.704L9.500 10.500"/><path d="M16.500 7.500 19 5"/><path d="m17.500 10.500 3.148 3.148a1.205 1.205 0 0 1 0 1.704l-2.296 2.296a1.205 1.205 0 0 1-1.704 0L13.500 14.500"/><path d="M9 21a6 6 0 0 0-6-6"/><path d="M9.352 10.648a1.205 1.205 0 0 0 0 1.704l2.296 2.296a1.205 1.205 0 0 0 1.704 0l4.296-4.296a1.205 1.205 0 0 0 0-1.704l-2.296-2.296a1.205 1.205 0 0 0-1.704 0z"/>',
  signal: '<path d="M2 20h.01"/><path d="M7 20v-4"/><path d="M12 20v-8"/><path d="M17 20V8"/><path d="M22 4v16"/>',
  shield: '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/>',
  gauge: '<path d="m12 14 4-4"/><path d="M3.34 19a10 10 0 1 1 17.32 0"/>',
  fold: '<rect width="18" height="18" x="3" y="3" rx="2"/><path d="M15 3v18"/><path d="m8 9 3 3-3 3"/>',
  unfold: '<rect width="18" height="18" x="3" y="3" rx="2"/><path d="M15 3v18"/><path d="m10 15-3-3 3-3"/>',
  frame: '<path d="M8 3H5a2 2 0 0 0-2 2v3"/><path d="M21 8V5a2 2 0 0 0-2-2h-3"/><path d="M3 16v3a2 2 0 0 0 2 2h3"/><path d="M16 21h3a2 2 0 0 0 2-2v-3"/>',
}

export const STATE = {
  closed: t`Cierre total`, one_lane: t`Paso en un carril`, caution: t`Precaución`,
  unconfirmed: t`Aviso vencido, sin confirmar`, open: t`Reabierta`, none: t`Sin avisos`,
}

const FLOW = { stop_go: t`Paso intermitente`, turns: t`Paso alternado`, partial: t`Paso parcial` }
/** The state of a notice, with how the cars go by if it is known. */
export const stateOf = e => e.state === 'one_lane' && FLOW[e.flow] || STATE[e.state]

const SVG = 'http://www.w3.org/2000/svg'
export function icon(name, size) {
  const svg = document.createElementNS(SVG, 'svg')
  svg.setAttribute('viewBox', '0 0 24 24')
  svg.setAttribute('class', 'icon')
  svg.setAttribute('aria-hidden', 'true')
  if (size) { svg.setAttribute('width', size); svg.setAttribute('height', size) }
  svg.innerHTML = ICONS[name] // constants above, never text from a notice
  return svg
}
export function shape(tag, attributes = {}, ...children) {
  const node = document.createElementNS(SVG, tag)
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value)
  node.append(...children)
  return node
}

/** el('p', {class: 'x'}, 'text', child): text is always added as text, not as HTML. */
export function el(tag, attributes = {}, ...children) {
  const node = document.createElement(tag)
  for (const [key, value] of Object.entries(attributes)) {
    if (key.startsWith('on')) node.addEventListener(key.slice(2), value)
    else if (value === true) node.setAttribute(key, '')
    else if (value !== false && value != null) node.setAttribute(key, value)
  }
  node.append(...children.flat().filter(child => child != null && child !== false))
  return node
}
/** Changes what is inside a node, skipping what is missing. */
export const put = (node, ...children) => node.replaceChildren(...children.flat().filter(child => child != null && child !== false))
export const link = (url, ...text) => el('a', { href: url, target: '_blank', rel: 'noopener noreferrer' }, ...text)

/** A trip that does not leave from Tuxtla says it in its name: 'tapachula--comitan'. */
export const startOf = id => id.includes('--') ? id.split('--')[0] : 'tuxtla'
export const leavingFrom = start => start === 'tuxtla' ? '' : '?from=' + start
export const startName = trip => trip.from?.name ?? 'Tuxtla' // a trip that was kept some time ago does not say it
/** The same trip, the other way round. */
export const wayBack = id => { const [a, b] = id.includes('--') ? id.split('--') : ['tuxtla', id]; return b === 'tuxtla' ? a : `${b}--${a}` }

/** The address is relative: the same page also works inside a folder. */
export async function api(path, body) {
  const response = await fetch('api' + path, body === undefined ? {} : {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  })
  const data = await response.json().catch(() => ({}))
  if (!response.ok) {
    const detail = typeof data.detail === 'string' ? data.detail : t`Revisa los datos del formulario.`
    throw Object.assign(new Error(detail), { status: response.status })
  }
  if (response.headers.get('X-Tramo-Saved')) data.saved = true // it comes from the phone and not from the server
  return data
}

const ZONE = { timeZone: 'America/Mexico_City' }
const clock = new Intl.DateTimeFormat('es-MX', { ...ZONE, hour: 'numeric', minute: '2-digit', hour12: true })
const LOCALE = english ? 'en-US' : 'es-MX' // the hours are written the same in both: 8:20 a.m.
const day = new Intl.DateTimeFormat(LOCALE, { ...ZONE, day: 'numeric', month: 'short' })
const word = new Intl.DateTimeFormat(LOCALE, { ...ZONE, weekday: 'long' })

/** '8 dic' */
export const shortDay = seconds => day.format(new Date(seconds * 1000))
/** 'hoy, 8:20 a.m.' or '8 dic, 8:20 a.m.' */
export function when(seconds, now) {
  return `${shortDay(seconds) === shortDay(now) ? t`hoy` : shortDay(seconds)}, ${hour(seconds)}`
}

/** '8:00 a.m.' */
export const hour = seconds => clock.format(new Date(seconds * 1000)).replace(/\s*([ap])\.\s*m\./, ' $1.m.')
/** '8 a.m.', or '8:20 a.m.' if it is not on the hour */
export const shortHour = seconds => hour(seconds).replace(':00', '')

/** '2026-12-24' -> 'jueves 24' */
export const dayName = date => `${word.format(new Date(date + 'T12:00:00-06:00'))} ${+date.slice(8)}`
/** The day in Chiapas: '2026-12-24' */
export const dateOf = seconds => new Date((seconds - 21600) * 1000).toISOString().slice(0, 10)
/** The hour as it travels in a link: '202612240600' */
export const stampOf = seconds => new Date((seconds - 21600) * 1000).toISOString().replace(/\D/g, '').slice(0, 12)
/** Midnight of that day in Chiapas, which has no summer time. */
export const midnight = seconds => Math.floor((seconds - 21600) / 86400) * 86400 + 21600
/** 'Hoy', 'Mañana' or 'Jueves' */
export function dayWord(seconds, now) {
  const days = Math.round((midnight(seconds) - midnight(now)) / 86400)
  if (days < 2) return [t`Hoy`, t`Mañana`][days] ?? t`Ayer`
  const text = word.format(new Date(seconds * 1000))
  return text[0].toUpperCase() + text.slice(1)
}

const NEAR = /^(hoy|mañana|ayer|today|tomorrow|yesterday)$/i
/** That day in the middle of a sentence: 'hoy', 'jueves'. English keeps the capital of its days. */
export const inside = day => english && !NEAR.test(day) ? day : day.toLowerCase()
/** And when something happens on it: 'hoy', 'el jueves' */
export const onDay = day => NEAR.test(day) ? day.toLowerCase() : t`el ${inside(day)}`

export function ago(seconds, now) {
  const minutes = Math.max(0, Math.round((now - seconds) / 60))
  if (minutes < 1) return t`hace un momento`
  if (minutes < 60) return t`hace ${minutes} min`
  const hours = Math.round(minutes / 60)
  return hours < 48 ? t`hace ${hours} h` : t`hace ${Math.round(hours / 24)} días`
}
export const duration = m => m < 60 ? `${Math.round(m)} min` : `${Math.floor(m / 60)} h${Math.round(m % 60) ? ` ${Math.round(m % 60)} min` : ''}`
/** Closes a sentence. "4:49 a.m." already ends in a full stop. */
export const dot = text => text.endsWith('.') ? text : text + '.'
export const number = n => Math.round(n).toLocaleString('es-MX')
export const people = n => n === 1 ? t`1 persona` : t`${number(n)} personas`
