import { STATE, ago, api, el, icon, when } from './common.js'

const $ = id => document.getElementById(id)
const form = $('notice')
let info = null, board = null, draft = null, names = {}

const say = text => { $('message').textContent = text }
const option = (value, text) => el('option', { value }, text)

/** '86+400' -> 86.4, '' -> null, anything else -> NaN */
function km(text) {
  if (!text.trim()) return null
  const match = text.trim().match(/^(?:km\.?\s*)?(\d{1,4})(?:\s*\+\s*(\d{3})|\.(\d{1,3}))?$/i)
  return match ? Number(match[1]) + (match[2] ? Number(match[2]) / 1000 : match[3] ? Number('0.' + match[3]) : 0) : NaN
}
const kmText = n => n == null ? '' : `${Math.floor(n)}` + (n % 1 ? '+' + String(Math.round(n % 1 * 1000)).padStart(3, '0') : '')

// The form always speaks Chiapas time (UTC-6), wherever the computer is.
const toField = seconds => new Date((seconds - 6 * 3600) * 1000).toISOString().slice(0, 16)
const fromField = text => Date.parse(text + ':00-06:00') / 1000

function fill(values = {}) {
  draft = values.draft ?? null
  $('form-title').textContent = values.event ? 'Actualizar aviso' : draft ? 'Confirmar aviso' : 'Nuevo aviso'
  form.url.value = values.url ?? ''
  form.source.value = values.source ?? 'pc'
  form.published.value = toField(values.published_at ?? board.now)
  chooseRoad(values.section)
  form.km_from.value = kmText(values.km_from)
  form.km_to.value = kmText(values.km_to)
  form.status.value = values.status ?? ''
  form.hours.value = String(values.hours ?? 12)
  form.text.value = (values.text ?? '').slice(0, 400)
  form.event.value = String(values.event ?? '')
}

/** A road with posts can be chosen whole, giving the kilometre, or by one of its parts. */
function chooseRoad(section) {
  if (section) form.road.value = info.roads.find(r => r.id === section || r.parts.some(p => p.id === section))?.name ?? ''
  else if (section === undefined) form.road.value = ''
  const road = info.roads.find(r => r.name === form.road.value)
  const parts = (road?.parts ?? []).map(p => option(p.id, p.kms ? `${p.name} (km ${Math.ceil(p.kms[0])} a ${Math.floor(p.kms[1])})` : p.name))
  if (road && road.id !== road.parts[0].id) parts.unshift(option(road.id, 'Donde caiga el kilómetro'))
  form.section.replaceChildren(...parts)
  form.section.value = section || (parts[0]?.value ?? '')
  sectionChanged()
}

function sectionChanged() {
  const road = info.roads.find(r => r.name === form.road.value)
  const part = road?.parts.find(p => p.id === form.section.value)
  $('kms').hidden = Boolean(part && !part.kms)
  form.km_from.required = Boolean(road && !part)
  if ($('kms').hidden) form.km_from.value = form.km_to.value = ''
}

function lists() {
  $('drafts').replaceChildren(...info.drafts.length ? info.drafts.map(d => el('article', { class: 'card' },
    el('h3', {}, d.title), el('p', { class: 'small' }, `${info.sources[d.source]}, ${when(d.published_at, board.now)} `,
      el('a', { href: d.url, target: '_blank', rel: 'noopener noreferrer' }, 'Ver publicación')),
    el('p', { class: 'body' }, d.text),
    el('div', { class: 'actions' },
      el('button', { type: 'button', onclick: () => {
        // Same road, still active: probably the next chapter of that event.
        const event = board.events.find(e => e.section === d.suggestion.section)?.event
        fill({ ...d, ...d.suggestion, draft: d.id, event })
        form.scrollIntoView({ block: 'start' }); form.road.focus()
      } }, 'Revisar'),
      el('button', { type: 'button', class: 'quiet', onclick: () => act(() => api(`/drafts/${d.id}/dismiss`, {}), 'Descartado.') }, 'Descartar'))))
    : [el('p', {}, 'Nada por revisar.')])
  $('published-list').replaceChildren(...board.events.length ? board.events.map(e => {
    const sent = info.deliveries[e.id] ?? {}
    return el('article', { class: 'card' }, el('h3', { class: `state ${e.state}` }, icon(e.state), STATE[e.state]),
      el('p', {}, e.where),
      el('p', { class: 'small' }, e.trips.length ? `Afecta a: ${e.trips.map(t => names[t]).join(', ')}.` : 'No afecta el camino habitual a ningún destino.'),
      el('p', { class: 'small' }, `${e.auto ? 'Se publicó solo' : 'Lo publicó un editor'}, ${when(e.published_at, board.now)} | Telegram: ${sent.sent ?? 0} entregados${sent.failed ? `, ${sent.failed} fallidos` : ''}.`),
      el('div', { class: 'actions' },
        el('button', { type: 'button', class: 'quiet', onclick: () => { fill({ ...e, url: '', text: '', status: '', published_at: board.now, source: e.source_id, km_to: e.km_to }); form.url.focus() } }, 'Actualizar'),
        withdrawButton(e)))
  }) : [el('p', {}, 'No hay avisos vigentes.')])
  $('reports').replaceChildren(...board.reports.length ? board.reports.map(r => el('article', { class: 'card' },
    el('h3', {}, `${r.text}, cerca de ${r.near}`),
    el('p', { class: 'small' }, `${r.people === 1 ? '1 persona' : `${r.people} personas`}, ${when(r.at, board.now)}`),
    el('div', { class: 'actions' },
      el('button', { type: 'button', class: 'quiet', onclick: () => act(() => api('/reports/hide', { ids: r.ids }), 'Ocultado del mapa.') }, 'Ocultar'))))
    : [el('p', {}, 'Nadie ha reportado en las últimas 6 horas.')])
  $('alone').checked = info.alone
  $('editors').replaceChildren(...info.editors.map(e => el('li', {}, el('span', {}, el('b', {}, e.name), el('small', {}, `Publica desde su Telegram, ${when(e.since, board.now)}`)),
    el('button', { type: 'button', class: 'quiet', onclick: () => act(() => api(`/editors/${e.chat}/remove`, {}), `${e.name} ya no puede publicar.`) }, 'Quitar'))))
  const reading = (name, good, text) => el('li', { class: good ? 'open' : 'caution' }, icon(good ? 'open' : 'caution'), el('span', {}, el('b', {}, name), el('small', {}, text)))
  $('sources').replaceChildren(...Object.values(info.health).map(s => reading(s.name, !s.error && !s.late, [
    s.read_at ? `Leído ${ago(s.read_at, board.now)}.` : s.error ? 'No se ha podido leer.' : 'Todavía no se lee.', s.error,
    s.detail, s.readings ? `En 24 horas: ${s.readings === 1 ? 'una lectura' : `${s.readings} lecturas`}, ${s.failed ? `${s.failed} sin respuesta` : 'todas bien'}.` : null].filter(Boolean).join(' '))),
  reading('Bot de Telegram', board.telegram && !info.bot_error, info.bot_error ? `No conecta: ${info.bot_error}` : board.telegram ? `Conectado como @${board.telegram}.` : 'Apagado.'))
}

/** Two presses instead of a browser dialog. */
function withdrawButton(event) {
  let sure = false
  const reached = info.deliveries[event.id]?.sent
  const button = el('button', { type: 'button', class: 'quiet', onclick: () => {
    if (sure) return act(() => api(`/notices/${event.id}/withdraw`, {}), reached ? 'Retirado. Avisamos a quien lo había recibido.' : 'Retirado.')
    sure = true
    button.textContent = 'Sí, retirarlo'
    setTimeout(() => { sure = false; button.textContent = 'Retirar por error' }, 4000)
  } }, 'Retirar por error')
  return button
}

async function load() {
  try {
    let places
    ;[info, board, places] = await Promise.all([api('/editor'), api('/board'), api('/places')])
    names = Object.fromEntries(places.places.map(p => [p.id, p.name]))
  } catch (error) {
    if (error.status !== 401) return say(error.message)
    $('login').hidden = false; $('work').hidden = $('tools').hidden = true
    return
  }
  $('login').hidden = true; $('work').hidden = $('tools').hidden = false
  $('replay').hidden = $('advance').hidden = !board.replay
  $('check').hidden = $('watch').hidden = $('room').hidden = board.replay
  const kept = { status: form.status.value, source: form.source.value, event: form.event.value }
  form.source.replaceChildren(...Object.entries(info.sources).map(([id, name]) => option(id, name)))
  $('roads').replaceChildren(...info.roads.map(r => el('option', { value: r.name })))
  form.status.replaceChildren(option('', 'Elige el estado'), ...Object.entries(info.statuses).map(([id, name]) => option(id, name)))
  form.event.replaceChildren(option('', 'No, es nuevo'), ...board.events.map(e => option(e.event, `${STATE[e.state]}: ${e.where}`)))
  if (!form.published.value) fill()
  else for (const [name, value] of Object.entries(kept)) form[name].value = value
  lists()
  if (info.bot_error) say(`El bot de Telegram tiene un problema: ${info.bot_error}`)
}

async function act(job, done) {
  try {
    const result = await job()
    await load()
    say(typeof done === 'function' ? done(result) : done)
    return true
  } catch (error) {
    say(error.message)
    if (error.status === 401) load()
    return false
  }
}

form.addEventListener('submit', async event => {
  event.preventDefault()
  const from = km(form.km_from.value), to = km(form.km_to.value)
  if (Number.isNaN(from) || Number.isNaN(to)) return say('Escribe el kilómetro así: 86+400')
  if (from == null && to != null) return say('Falta el kilómetro donde empieza.')
  $('publish').disabled = true
  const published = await act(() => api('/notices', {
    section: form.section.value, km_from: from, km_to: to, status: form.status.value, text: form.text.value,
    source: form.source.value, url: form.url.value, published_at: fromField(form.published.value),
    hours: Number(form.hours.value), event: form.event.value ? Number(form.event.value) : null, draft,
  }), () => board.telegram ? 'Publicado. Ya está en el mapa y va en camino por Telegram.' : 'Publicado. Ya está en el mapa.')
  if (published) { fill(); setTimeout(load, 2500) }
  $('publish').disabled = false
})
/** The link works once and for some minutes, so it is made only when somebody asks for it. */
$('invite').addEventListener('click', async () => {
  try {
    const { url } = await api('/editor/invite', {})
    $('invited').replaceChildren(el('a', { class: 'button', href: url, target: '_blank', rel: 'noopener noreferrer' }, 'Abrir en Telegram'), $('invite'))
    $('invite').textContent = 'Hacer otro enlace'
    say('Ábrelo en el teléfono que va a publicar y presiona Iniciar. Sirve una vez y dura 15 minutos.')
  } catch (error) { say(error.message) }
})
$('alone').addEventListener('change', () => act(() => api('/editor/alone', { on: $('alone').checked }), r => r.alone ? 'Lo que digan varias fuentes se publica solo.' : 'Todo espera a que lo revises.'))
/** What an authority posted, pasted as it is. It fills what it understands and says what is missing. */
$('read').addEventListener('click', async () => {
  const text = $('post').value.trim()
  if (!text) return $('post').focus()
  try {
    const found = await api('/editor/read', { text }), at = found.section && board.events.find(e => e.section === found.section)?.event
    fill({ ...found, event: at || undefined })
    if (found.road) { form.road.value = found.road; chooseRoad(null) }
    const missing = [[form.url, 'el enlace'], [form.road, 'la carretera'], [form.km_from, 'el kilómetro'], [form.status, 'el estado']].filter(([field]) => !field.value && !(field === form.km_from && $('kms').hidden))
    say(missing.length ? `Listo. Falta ${missing.map(([, name]) => name).join(', ')}. Revisa también la hora de la publicación.` : 'Listo. Revísalo, y también la hora de la publicación, antes de publicar.')
    ;(missing[0]?.[0] ?? form.published).focus()
    $('post').value = ''
  } catch (error) { say(error.message) }
})
form.road.addEventListener('input', () => chooseRoad(null))
form.section.addEventListener('change', sectionChanged)
$('clear').addEventListener('click', () => fill())
$('check').addEventListener('click', () => { say('Leyendo...'); act(() => api('/sources/check', {}), r => r.bulletins.error ? `Protección Civil: ${r.bulletins.error}` : 'Leído.') })
$('advance').addEventListener('click', () => act(() => api('/replay/advance', {}), r => { if (r.advanced) fill(); return r.advanced ? 'Avanzamos: hay una publicación nueva por revisar.' : 'No quedan más publicaciones ese día.' }))
$('logout').addEventListener('click', () => act(() => api('/logout', {}), 'Saliste.'))
$('login').addEventListener('submit', event => {
  event.preventDefault()
  act(() => api('/login', { password: $('password').value }), '').then(ok => { if (ok) $('password').value = '' })
})
load()
