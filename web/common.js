// Shared by the map and the editor panel.

const ICONS = { // Lucide, ISC licence
  closed: '<circle cx="12" cy="12" r="10"/><path d="m4.9 4.9 14.2 14.2"/>',
  one_lane: '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4"/><path d="M12 17h.01"/>',
  caution: '<circle cx="12" cy="12" r="10"/><path d="M12 8v4"/><path d="M12 16h.01"/>',
  unconfirmed: '<circle cx="12" cy="12" r="10"/><path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3"/><path d="M12 17h.01"/>',
  open: '<circle cx="12" cy="12" r="10"/><path d="m9 12 2 2 4-4"/>',
  none: '<circle cx="12" cy="12" r="10"/><path d="M8 12h8"/>',
}

export const STATE = {
  closed: 'Cierre total', one_lane: 'Paso en un carril', caution: 'Precaución',
  unconfirmed: 'Aviso vencido, sin confirmar', open: 'Reabierta', none: 'Sin avisos',
}

export function icon(name) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg')
  svg.setAttribute('viewBox', '0 0 24 24')
  svg.setAttribute('class', 'icon')
  svg.setAttribute('aria-hidden', 'true')
  svg.innerHTML = ICONS[name] // constants above, never text from a notice
  return svg
}

/** el('p', {class: 'x'}, 'text', child): text is always added as text, not as HTML. */
export function el(tag, attributes = {}, ...children) {
  const node = document.createElement(tag)
  for (const [key, value] of Object.entries(attributes)) {
    if (key.startsWith('on')) node.addEventListener(key.slice(2), value)
    else if (value === true) node.setAttribute(key, '')
    else if (value !== false && value != null) node.setAttribute(key, value)
  }
  node.append(...children.filter(child => child != null))
  return node
}

export async function api(path, body) {
  const response = await fetch('/api' + path, body === undefined ? {} : {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  })
  const data = await response.json().catch(() => ({}))
  if (!response.ok) {
    const detail = typeof data.detail === 'string' ? data.detail : 'Revisa los datos del formulario.'
    throw Object.assign(new Error(detail), { status: response.status })
  }
  return data
}

const ZONE = { timeZone: 'America/Mexico_City' }
const clock = new Intl.DateTimeFormat('es-MX', { ...ZONE, hour: 'numeric', minute: '2-digit', hour12: true })
const day = new Intl.DateTimeFormat('es-MX', { ...ZONE, day: 'numeric', month: 'short' })
const weekday = new Intl.DateTimeFormat('es-MX', { ...ZONE, weekday: 'long', day: 'numeric' })

/** 'hoy, 8:20 a.m.' or '8 dic, 8:20 a.m.' */
export function when(seconds, now) {
  const date = new Date(seconds * 1000)
  const same = day.format(date) === day.format(new Date(now * 1000))
  return `${same ? 'hoy' : day.format(date)}, ${clock.format(date)}`
}

/** '8:00 a.m.' */
export const hour = seconds => clock.format(new Date(seconds * 1000))

/** '2026-12-24' -> 'jueves 24' */
export const dayName = date => weekday.format(new Date(date + 'T12:00:00-06:00')).replace(',', '')

export function ago(seconds, now) {
  const minutes = Math.max(0, Math.round((now - seconds) / 60))
  if (minutes < 1) return 'hace un momento'
  if (minutes < 60) return `hace ${minutes} min`
  const hours = Math.round(minutes / 60)
  return hours < 48 ? `hace ${hours} h` : `hace ${Math.round(hours / 24)} días`
}
