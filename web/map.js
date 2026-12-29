// The live map: our own picture of the relief, the roads of the state, the trip on top
// and the rain that is expected at the hour in which the van is where you left it.
import * as maplibregl from './vendor/maplibre/maplibre-gl.mjs'
import { STATE, ago, api, dayWord, dot, duration, el, hour, icon, link, people, put, shortHour, when } from './common.js'
import { farRows, farText } from './far.js'
import { calm, clamp, fit, mix, smooth } from './motion.js'
import { drawCar, parked } from './car.js'
import { RAIN, beyond, corners, hourly, minuteAt, passing, pointAt, strength, sunAt } from './way.js'
import { heard, t } from './words.js'

const PICTURE = [[-94.92188, 18.64625], [-90, 18.64625], [-90, 13.9234], [-94.92188, 13.9234]] // scripts/draw_map.py
const FIELD = [[-94.5, 18.3], [-90, 18.3], [-90, 14.2], [-94.5, 14.2]]  // where the rain is painted
const WIDE = 180                                                        // pixels of that picture
const CLOSE = 9                                                         // from this zoom on, live tiles add detail
const INK = '#10302f', PAPER = '#e6eeea'
const LAND = [0, '#dcebd2', 150, '#cfe4ca', 600, '#b9d8bc', 1100, '#9cc8ab', 1700, '#7db398', 2300, '#639d86', 3200, '#4d8574', 4000, '#3f7466']
const DAY = [[86, 160, 208, .5], [36, 112, 166, .68], [14, 60, 100, .8]], NIGHT = [[96, 160, 200, .42], [130, 196, 236, .62], [196, 230, 250, .82]]

const nameInside = name => { const said = heard(name); return said[0].toLowerCase() + said.slice(1) }
const themed = () => Number(document.documentElement.dataset.theme === 'dark')
const none = { type: 'FeatureCollection', features: [] }
const many = features => ({ type: 'FeatureCollection', features })
const line = (coordinates, properties = {}) => ({ type: 'Feature', properties, geometry: { type: 'LineString', coordinates } })
const spot = (coordinates, properties = {}) => ({ type: 'Feature', properties, geometry: { type: 'Point', coordinates } })
const ROUND = { 'line-cap': 'round', 'line-join': 'round' }
const grow = (...stops) => ['interpolate', ['linear'], ['zoom'], ...stops]
const comes = most => grow(CLOSE, 0, CLOSE + 1, most)
const wide = zoomed => ({ minzoom: CLOSE, ...zoomed })
const by = (...sizes) => ['match', ['get', 'people'], 15000, sizes[0], 5000, sizes[1], sizes[2]]
const RISK = { slides: '#7a4a1e', floods: '#1c6ea4' }

const SOME = ['>=', ['get', 'worth'], ['step', ['zoom'], 30000, 7, 14000, 8, 7000, 9, 2500, 10, 0]] // from far, only the bigger ones have a name
const PLAIN = ['==', ['get', 'state'], 'none'], OUTING = ['match', ['get', 'kind'], ['beach', 'nature', 'ruins'], true, false] // where people go for a day out
const byKind = (city, small, outing) => ['case', OUTING, outing, ['==', ['get', 'kind'], 'town'], small, ['>=', ['get', 'people'], 60000], city[0], city[1]]
const WORTH = { beach: 20000, nature: 12000, ruins: 12000 } // few people live on a beach and everybody looks for it
const AROUND = ['literal', ['left', [.85, 0], 'right', [-.85, 0], 'bottom', [0, -.85], 'top', [0, .85]]]
const LAST = ['literal', [...AROUND[1], 'left', [2.6, 0], 'right', [-2.6, 0], 'left', [2.6, -1.6], 'right', [-2.6, -1.6]]], FIRST = ['literal', ['top', [0, .8], 'right', [-1.4, 0]]] // the van is over the first town
const EDGE = ['literal', ['top', [0, .85], 'bottom', [0, -.85], 'right', [-.85, 0], 'left', [.85, 0]]] // beside the edge of the screen there is no room on the right

function style(rain) {
  return {
    version: 8, transition: { duration: 160, delay: 0 },
    sources: {
      picture: { type: 'image', url: new URL('relief.webp', import.meta.url).href, coordinates: PICTURE },
      base: { type: 'vector', url: 'https://tiles.openfreemap.org/planet' },
      relief: { type: 'raster-dem', tiles: ['https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png'], encoding: 'terrarium', tileSize: 256, maxzoom: 12 },
      rain: { type: 'canvas', canvas: rain, coordinates: FIELD, animate: false },
      roads: { type: 'geojson', data: none }, numbers: { type: 'geojson', data: none }, weak: { type: 'geojson', data: none }, others: { type: 'geojson', data: none }, far: { type: 'geojson', data: none },
      trip: { type: 'geojson', data: none }, block: { type: 'geojson', data: none },
      places: { type: 'geojson', data: none }, stops: { type: 'geojson', data: none }, risks: { type: 'geojson', data: none }, room: { type: 'geojson', data: none },
    },
    layers: [
      { id: 'paper', type: 'background', paint: { 'background-color': PAPER } },
      { id: 'picture', type: 'raster', source: 'picture', paint: { 'raster-fade-duration': 0 } },
      // Closer, the picture is not enough
      { id: 'heights', type: 'color-relief', source: 'relief', ...wide(), paint: { 'color-relief-opacity': comes(1), 'color-relief-color': ['interpolate', ['linear'], ['elevation'], ...LAND] } },
      { id: 'shade', type: 'hillshade', source: 'relief', ...wide(), paint: { 'hillshade-exaggeration': comes(.45), 'hillshade-shadow-color': '#1d5a56', 'hillshade-highlight-color': '#fffdf0', 'hillshade-accent-color': '#3f7466', 'hillshade-illumination-direction': 315 } },
      { id: 'rivers', type: 'line', source: 'base', 'source-layer': 'waterway', ...wide(), filter: ['==', ['get', 'class'], 'river'], layout: ROUND, paint: { 'line-color': '#7dbabd', 'line-opacity': comes(1), 'line-width': grow(9, .8, 13, 4) } },
      { id: 'water', type: 'fill', source: 'base', 'source-layer': 'water', ...wide(), paint: { 'fill-color': '#8cc4c6', 'fill-opacity': comes(1) } },
      { id: 'streets', type: 'line', source: 'base', 'source-layer': 'transportation', ...wide(), filter: ['match', ['get', 'class'], ['motorway', 'trunk', 'primary', 'secondary', 'tertiary', 'minor'], true, false], layout: ROUND,
        paint: { 'line-color': '#fff', 'line-opacity': comes(.75), 'line-width': grow(9, .4, 13, ['match', ['get', 'class'], ['minor', 'tertiary'], 1.4, 3]) } },
      { id: 'night', type: 'background', paint: { 'background-color': '#062a30', 'background-opacity': 0 } },
      { id: 'rain', type: 'raster', source: 'rain', paint: { 'raster-fade-duration': 0, 'raster-opacity': 1 } },
      { id: 'roads-edge', type: 'line', source: 'roads', layout: ROUND, paint: { 'line-color': '#2f6a5e', 'line-opacity': .35, 'line-width': grow(6, 2, 10, 6) } },
      { id: 'roads', type: 'line', source: 'roads', layout: ROUND, paint: { 'line-color': '#fff', 'line-opacity': .92, 'line-width': grow(6, 1, 10, 3.4) } },
      { id: 'weak-edge', type: 'line', source: 'weak', layout: { ...ROUND, visibility: 'none' }, paint: { 'line-color': '#fff', 'line-width': grow(6, by(8, 5.4, 3.6), 10, by(17, 11, 7.5)) } },
      { id: 'weak', type: 'line', source: 'weak', layout: { ...ROUND, visibility: 'none' }, paint: { 'line-color': '#6b2d5c', 'line-width': grow(6, by(5.6, 3.2, 1.6), 10, by(13, 7.5, 4)) } },
      { id: 'others-edge', type: 'line', source: 'others', layout: ROUND, paint: { 'line-color': '#fff', 'line-width': 8 } },
      { id: 'others', type: 'line', source: 'others', layout: ROUND, paint: { 'line-color': '#146356', 'line-width': 4 } },
      { id: 'lights', type: 'circle', source: 'places', paint: { 'circle-color': '#ffce7a', 'circle-blur': 1, 'circle-opacity': 0, 'circle-radius': grow(6, ['interpolate', ['linear'], ['get', 'size'], 3, 5, 6, 17], 10, ['interpolate', ['linear'], ['get', 'size'], 3, 14, 6, 60]) } },
      { id: 'trip-edge', type: 'line', source: 'trip', layout: ROUND, paint: { 'line-color': '#fff', 'line-width': 9, 'line-opacity': .95 } },
      { id: 'trip', type: 'line', source: 'trip', filter: ['!', ['get', 'after']], layout: ROUND, paint: { 'line-color': '#ffb429', 'line-width': 5 } },
      { id: 'after', type: 'line', source: 'trip', filter: ['get', 'after'], layout: ROUND, paint: { 'line-color': '#7c908d', 'line-width': 4, 'line-dasharray': [.1, 2] } },
      { id: 'far', type: 'circle', source: 'far', paint: { 'circle-color': '#fff', 'circle-radius': grow(6, ['interpolate', ['linear'], ['get', 'size'], 2, 1.6, 4, 4], 10, ['interpolate', ['linear'], ['get', 'size'], 2, 4, 4, 10]), 'circle-stroke-color': '#b83a27', 'circle-stroke-width': grow(6, 1.5, 10, 3) } },
      { id: 'block-edge', type: 'line', source: 'block', layout: ROUND, paint: { 'line-color': '#fff', 'line-width': 13 } },
      { id: 'block', type: 'line', source: 'block', filter: ['!', ['get', 'vague']], layout: ROUND, paint: { 'line-color': ['match', ['get', 'state'], 'closed', '#b83a27', 'open', '#146356', '#d98a00'], 'line-width': 8 } },
      // It happened somewhere along here
      { id: 'block-vague', type: 'line', source: 'block', filter: ['get', 'vague'], layout: { 'line-cap': 'butt', 'line-join': 'round' }, paint: { 'line-color': ['match', ['get', 'state'], 'closed', '#b83a27', 'open', '#146356', '#d98a00'], 'line-width': 8, 'line-dasharray': [1.5, .8] } },
      { id: 'risks', type: 'circle', source: 'risks', layout: { visibility: 'none', 'circle-sort-key': ['match', ['get', 'kind'], 'floods', 1, 0] }, paint: { 'circle-color': ['match', ['get', 'kind'], 'floods', RISK.floods, RISK.slides], 'circle-radius': grow(6, 2.6, 10, 6), 'circle-stroke-color': '#fff', 'circle-stroke-width': grow(6, 1, 10, 2) } },
      { id: 'risks-wet', type: 'circle', source: 'risks', filter: ['in', ['get', 'in'], ['literal', []]], layout: { visibility: 'none' }, paint: { 'circle-color': ['match', ['get', 'kind'], 'floods', RISK.floods, RISK.slides], 'circle-radius': grow(6, 5, 10, 9), 'circle-stroke-color': '#ffb429', 'circle-stroke-width': grow(6, 2.4, 10, 4) } },
      { id: 'places', type: 'circle', source: 'places', layout: { 'circle-sort-key': ['get', 'worth'] }, paint: { 'circle-color': ['case', ['all', PLAIN, OUTING], '#0e7490', '#fff'],
        'circle-radius': grow(6, ['case', PLAIN, byKind([4, 2.2], 1.5, 2.8), 3], 10, ['case', PLAIN, byKind([8, 5], 4, 6), 6]),
        // A town whose way is closed is not where it is closed: a ring, and the red line is the road
        'circle-stroke-color': ['match', ['get', 'state'], 'closed', '#b83a27', 'open', '#146356', 'none', ['case', OUTING, '#fff', '#2f6a5e'], '#d98a00'], 'circle-stroke-width': grow(6, ['case', PLAIN, byKind([1.8, 1.2], .8, 1.1), 1.8], 10, ['case', PLAIN, 2, 3]) } },
      // The number of each road, as the signs beside it
      { id: 'numbers', type: 'symbol', source: 'numbers', minzoom: 6.4, layout: { 'text-field': ['get', 'number'], 'text-font': ['Bold', 'Gabarito'], 'text-size': 11.5, 'icon-image': 'plate', 'icon-text-fit': 'both', 'icon-text-fit-padding': [1, 5, 1, 5], 'text-padding': 18, 'icon-padding': 18 }, paint: { 'text-color': '#10302f' } },
      { id: 'villages', type: 'symbol', source: 'base', 'source-layer': 'place', minzoom: 10, filter: ['==', ['get', 'class'], ''], layout: { 'text-field': ['get', 'name'], 'text-font': ['Medium', 'Gabarito'], 'text-size': 12, 'text-padding': 8 }, paint: { 'text-color': '#35524f', 'text-halo-color': '#ffffffd9', 'text-halo-width': 1.4 } },
      { id: 'names', type: 'symbol', source: 'places', filter: SOME, layout: { 'text-field': ['get', 'name'], 'text-font': ['Medium', 'Gabarito'], 'text-size': grow(6, 11.5, 10, 15), 'text-variable-anchor': ['left', 'right', 'top', 'bottom'], 'text-radial-offset': .6, 'text-justify': 'auto', 'symbol-sort-key': ['-', 0, ['get', 'worth']], 'text-padding': 5 }, paint: { 'text-color': INK, 'text-halo-color': '#ffffffd9', 'text-halo-width': 1.6 } },
      { id: 'stops', type: 'circle', source: 'stops', paint: { 'circle-color': '#fff', 'circle-radius': grow(6.8, ['case', ['get', 'end'], 5, 2.4], 8.2, ['case', ['get', 'end'], 6, 4.2]), 'circle-stroke-color': '#0a2f2b', 'circle-stroke-width': grow(6.8, 2, 8.2, 3) } },
      { id: 'towns', type: 'symbol', source: 'stops', layout: { 'text-field': ['format', ['get', 'name'], {}, '\n', {}, ['get', 'time'], { 'font-scale': .84, 'text-font': ['literal', ['Medium', 'Gabarito']] }, ['get', 'rain'], { 'font-scale': .84, 'text-font': ['literal', ['Medium', 'Gabarito']] }], 'text-font': ['Bold', 'Gabarito'], 'text-size': ['case', ['get', 'end'], 17, 14.5], 'text-line-height': 1.12, 'text-variable-anchor-offset': ['case', ['get', 'start'], FIRST, ['get', 'edge'], EDGE, ['get', 'end'], LAST, AROUND], 'text-justify': 'auto', 'symbol-sort-key': ['get', 'order'], 'text-padding': 3 }, paint: { 'text-color': INK, 'text-halo-color': '#fffffff2', 'text-halo-width': 2 } },
      // The signs are buttons over the map: this keeps the names away from them
      { id: 'room', type: 'symbol', source: 'room', layout: { 'icon-image': ['get', 'size'], 'icon-anchor': ['get', 'anchor'], 'icon-offset': ['get', 'offset'], 'icon-allow-overlap': true } },
    ],
  }
}

/** Where the number of each road can be, every few kilometres: its pieces in as few lines as they make, and points along them. */
const SIGNS = .16 // degrees between two signs of the same road
function signsOf(sections) {
  const ends = l => [String(l[0]), String(l.at(-1))], found = []
  for (const number of new Set(sections.map(s => s.number))) {
    const left = sections.filter(s => s.number === number).map(s => s.line)
    while (left.length) {
      let long = left.pop()
      for (let i = 0; i < left.length; i++) {
        const [a, b] = ends(long), [c, d] = ends(left[i]), next = left[i]
        const joined = b === c ? [...long, ...next.slice(1)] : b === d ? [...long, ...[...next].reverse().slice(1)] : a === d ? [...next, ...long.slice(1)] : a === c ? [...[...next].reverse(), ...long.slice(1)] : null
        if (joined) { long = joined; left.splice(i, 1); i = -1 }
      }
      let gone = SIGNS / 2
      long.forEach((p, i) => { if (i) gone += Math.hypot(p[0] - long[i - 1][0], p[1] - long[i - 1][1]); if (gone >= SIGNS) { gone = 0; found.push(spot(p, { number })) } })
    }
  }
  return found
}
/** The sign with the number of a road, that grows with it. */
function plate() {
  const pen = Object.assign(document.createElement('canvas'), { width: 40, height: 40 }).getContext('2d')
  pen.fillStyle = '#fff'; pen.strokeStyle = '#10302f'; pen.lineWidth = 2.5
  pen.beginPath(); pen.roundRect(2, 2, 36, 36, 10); pen.fill(); pen.stroke()
  return pen.getImageData(0, 0, 40, 40)
}

const OWN = [['trip', 'line-opacity', 1], ['trip-edge', 'line-opacity', .95], ['after', 'line-opacity', 1], ['others', 'line-opacity', 1], ['others-edge', 'line-opacity', 1], ['block', 'line-opacity', 1], ['block-edge', 'line-opacity', 1], ['block-vague', 'line-opacity', 1],
  ['stops', 'circle-opacity', 1], ['stops', 'circle-stroke-opacity', 1], ['towns', 'text-opacity', 1]]

/** The forecast painted by municipality in a small picture, softened: the rain does not end in a straight limit. */
function rainField(areas, forecast) {
  const y = lat => Math.asinh(Math.tan(lat * Math.PI / 180)), [w, n] = FIELD[0], [e, s] = FIELD[2]
  const TALL = Math.round(WIDE * (y(n) - y(s)) / ((e - w) * Math.PI / 180))
  const sheet = (a, b) => Object.assign(document.createElement('canvas'), { width: a, height: b })
  const flat = sheet(WIDE, TALL), tiny = sheet(46, Math.round(46 * TALL / WIDE)), final = sheet(WIDE, TALL)
  const own = { willReadFrequently: true } // small pictures that are read all the time: they stay out of the graphics card
  const pen = flat.getContext('2d', own), small = tiny.getContext('2d', own), last = final.getContext('2d', own)
  const shapes = areas.map(a => {
    const path = new Path2D()
    for (const ring of a.rings) { ring.forEach(([lon, lat], i) => path[i ? 'lineTo' : 'moveTo']((lon - w) / (e - w) * WIDE, (y(n) - y(lat)) / (y(n) - y(s)) * TALL)); path.closePath() }
    return { id: a.id, path }
  })
  let much = null, most = 0
  const tone = (mm, night) => { // light rain already shows, and from 10 mm on it does not get darker
    const list = night > .5 ? NIGHT : DAY, p = clamp(mm < 2.5 ? mm / 2.5 * .9 : .9 + (mm - 2.5) / 7.5 * 1.1, 0, 2), i = Math.min(1, Math.floor(p)), c = list[i].map((v, k) => mix(v, list[i + 1][k], p - i))
    return `rgb(${c[0].toFixed(0)} ${c[1].toFixed(0)} ${c[2].toFixed(0)} / ${(c[3] * smooth(0, .12, mm)).toFixed(3)})`
  }
  return {
    canvas: final,
    /** true if something changed */
    draw(at, night) {
      const rain = forecast()
      if (!rain) return false
      pen.clearRect(0, 0, WIDE, TALL); most = 0
      for (const s of shapes) {
        const mm = hourly(rain.municipalities[s.id]?.rain_mm ?? [], rain.from, at, 20) ?? 0
        if (mm <= 0) continue
        most = Math.max(most, mm)
        pen.fillStyle = pen.strokeStyle = tone(mm, night); pen.fill(s.path); pen.lineWidth = .7; pen.stroke(s.path)
      }
      small.clearRect(0, 0, tiny.width, tiny.height); last.clearRect(0, 0, WIDE, TALL)
      small.imageSmoothingQuality = last.imageSmoothingQuality = 'medium'
      small.drawImage(flat, 0, 0, tiny.width, tiny.height); last.drawImage(tiny, 0, 0, WIDE, TALL)
      much = most ? small.getImageData(0, 0, tiny.width, tiny.height).data : null
      return true
    },
    get most() { return forecast() ? most : null }, // null: there is no forecast to read
    /** How hard it rains, from 0 to 1, in a place given in parts of the picture. */
    at(px, py) { if (!much || px < 0 || py < 0 || px >= 1 || py >= 1) return 0; return much[(Math.floor(py * tiny.height) * tiny.width + Math.floor(px * tiny.width)) * 4 + 3] / 255 },
  }
}

/** Drops over the map, only where it rains. They are not a layer of the map, so the map can rest. */
function drops(canvas) {
  const pen = canvas.getContext('2d'), list = Array.from({ length: 150 }, () => ({ age: 9, wait: Math.random() * .6 }))
  let W = 1, H = 1
  return {
    resize(w, h) { const r = Math.min(devicePixelRatio || 1, 2); W = w; H = h; canvas.width = w * r; canvas.height = h * r; pen.setTransform(r, 0, 0, r, 0, 0) },
    clear() { pen.clearRect(0, 0, W, H) },
    draw(dt, much) {
      pen.clearRect(0, 0, W, H); pen.lineCap = 'round'; pen.lineWidth = 1.5
      for (const d of list) {
        d.age += dt
        if (d.age > d.life + .2 || d.life == null) {
          if ((d.wait -= dt) > 0) continue
          const x = Math.random() * W, y = Math.random() * H, m = much(x, y)
          if (Math.random() > m * 1.25) { d.wait = .03 + Math.random() * .1; d.life = null; continue }
          Object.assign(d, { x, y, age: calm.matches ? Math.random() * .3 : 0, life: .34 + Math.random() * .16, long: 7 + m * 9, wait: 0 })
        }
        const t = d.age / d.life
        if (t < 1) { // it falls
          const y = d.y + (t - 1) * 46, a = Math.min(1, t * 4) * .9
          pen.strokeStyle = `rgb(255 255 255 / ${a.toFixed(2)})`; pen.beginPath(); pen.moveTo(d.x + (1 - t) * 9, y); pen.lineTo(d.x + (1 - t) * 9 + d.long * .2, y - d.long); pen.stroke()
        } else { // and touches the ground
          const s = (d.age - d.life) / .2
          pen.strokeStyle = `rgb(255 255 255 / ${((1 - s) * .8).toFixed(2)})`; pen.beginPath(); pen.ellipse(d.x, d.y, 1 + s * 5, .5 + s * 2.4, 0, 0, 7); pen.stroke()
        }
      }
    },
  }
}

export async function createMap({ box, places, room, forecast, onplace, onway, onsign, onkm, onlabel, ontip }) {
  if (!document.querySelector('link[data-map]')) document.head.append(el('link', { rel: 'stylesheet', href: new URL('vendor/maplibre/maplibre-gl.css', import.meta.url).href, 'data-map': '' }))
  const [network, { areas }] = await Promise.all([api('/network'), api('/municipalities'), document.fonts.load('700 16px Gabarito').catch(() => {})])
  const field = rainField(areas, forecast), wet = el('canvas', { class: 'drops', 'aria-hidden': 'true' }), falling = drops(wet), holder = el('div', { class: 'tiles' })
  put(box, holder, wet)
  let way = null, trip = null, board = null, leaving = 0, km = 0, night = 0, marks = [], shown = { rain: true, clouds: false, risks: false, weak: false }

  const map = new maplibregl.Map({
    container: holder, style: style(field.canvas), bounds: corners(null, true), fitBoundsOptions: { padding: room() }, minZoom: 5, maxZoom: 14, attributionControl: false,
    pixelRatio: Math.min(devicePixelRatio || 1, 2), maxTileCacheZoomLevels: 2, fadeDuration: 0, renderWorldCopies: false, dragRotate: false, pitchWithRotate: false, touchPitch: false,
    locale: { 'Map.Title': t`Mapa de Chiapas`, 'AttributionControl.ToggleAttribution': t`Fuentes del mapa` },
  })
  map.touchZoomRotate.disableRotation(); map.keyboard.disableRotation()
  map.addControl(new maplibregl.AttributionControl({ compact: true, customAttribution: t`Carreteras y límites: INEGI. Relieve: Terrain Tiles, INEGI. Agua y pueblos pequeños: © OpenStreetMap. Lluvia: SMN` }), 'bottom-left')
  await new Promise((done, fail) => { map.once('load', done); map.once('webglcontextlost', () => fail(new Error('webgl'))); setTimeout(() => fail(new Error('timeout')), 9000) })
  box.querySelector('.maplibregl-ctrl-attrib')?.classList.remove('maplibregl-compact-show')
  for (const [name, w, h] of [['sign', 48, 62], ['told', 38, 38], ['pill', 112, 42], ['van', 62, 44]]) map.addImage(name, new ImageData(w, h))
  map.addImage('plate', plate(), { pixelRatio: 2, stretchX: [[14, 26]], stretchY: [[14, 26]], content: [6, 4, 34, 36] })
  map.getSource('roads').setData(many(network.sections.map(s => line(s.line))))
  map.getSource('numbers').setData(many(signsOf(network.sections.filter(s => s.number && !s.toll))))
  map.getSource('risks').setData(many(['slides', 'floods'].flatMap(kind => network[kind].map((r, i) => spot(r.point, { i, kind, in: r.in })))))
  map.getSource('weak').setData(many(network.weak.map(w => line(w.line, { people: w.people }))))

  // ---- The hour: rain, night and the lights of the towns

  const moment = () => leaving + (way ? minuteAt(way, km) * 60 : 0)
  let painted = null, dirty = 0, asleep = false, rained = 0, owed = false
  function paint(now = 0) {
    dirty = 0
    const at = moment(), h = sunAt(at).height, dark = smooth(-1, -10, h), dusk = smooth(12, 1, h) * (1 - dark), dim = Math.max(dark, themed()) // the dark theme lowers the light of the map, but the lamps are only lit at night
    if (painted === null || owed || Math.abs(at - painted) > 100 || Math.abs(dark - night) > .02) {
      const flip = painted === null || (dark > .5) !== (night > .5)
      painted = at; night = dark
      owed = shown.rain && !flip && now - rained < 45 // the rain changes slowly: under a fast finger every third frame is enough
      if (owed) soon(); else if (shown.rain && field.draw(at, dim)) { rained = now; const s = map.getSource('rain'); s.play(); s.pause() }
      const cover = shown.clouds ? 0 : 1
      map.setPaintProperty('night', 'background-color', dusk > dim ? '#e8702a' : '#04242d')
      map.setPaintProperty('night', 'background-opacity', cover * Math.max(dark * .78, themed() * .64, dusk * .13))
      map.setPaintProperty('lights', 'circle-opacity', cover * dark * .95)
      map.setPaintProperty('roads', 'line-opacity', .92 - .5 * dim * cover)
      soak(at)
      if (flip) {
        const deep = dim > .5 && cover
        for (const id of ['names', 'towns', 'villages']) { map.setPaintProperty(id, 'text-color', deep ? '#fff' : INK); map.setPaintProperty(id, 'text-halo-color', deep ? '#062a30e6' : '#fffffff0') }
      }
      keep()
    }
    onlabel?.({ at, most: field.most, wet: Boolean(soaked) })
  }
  const soon = () => { if (!asleep) dirty ||= requestAnimationFrame(paint) }
  document.documentElement.addEventListener('themed', () => { painted = null; soon() })
  let soaked = ''
  /** The hills and the streams where it rains hard at that hour stand out. */
  function soak(at) {
    if (!shown.risks) return
    const rain = forecast(), i = rain && Math.floor((at - rain.from) / 3600), wet = rain ? Object.keys(rain.municipalities).filter(code => strength(rain.municipalities[code].rain_mm[i]) > 1) : []
    if (wet.join() !== soaked) { soaked = wet.join(); map.setFilter('risks-wet', ['in', ['get', 'in'], ['literal', wet]]) }
  }
  let tight = null, asked = 0, far = false
  function hours(at) { // names of the towns with the hour you go by
    if (!way) return
    asked = at
    const rows = passing(way, at), end = rows.length - 1
    // Where every town will be when the camera arrives: beside the edge its name goes under the point
    tight = fit(rows.map(s => [s.lon, s.lat]), holder.clientWidth, holder.clientHeight, room(far), corners(trip, far)).map(([x]) => x > holder.clientWidth - 112)
    map.getSource('stops').setData(many(rows.map((s, i) => { const level = s.air ? strength(s.air.mm) : 0; return spot([s.lon, s.lat], { name: s.name, time: beyond(way, s.km) ? '' : hour(i === end ? at + way.minutes * 60 : s.at), rain: level ? '\n' + RAIN[level] : '', end: i === 0 || i === end, start: i === 0, edge: Boolean(tight?.[i]), order: i === 0 || i === end ? 0 : 5 - level - Math.log10(1 + s.people) / 10 }) })))
  }

  // ---- The drops: they move by themselves, and rest with the page

  let raf = 0, before = 0, away = true, touched = performance.now(), frame = null
  const where = () => { const a = map.unproject([0, 0]), b = map.unproject([holder.clientWidth, holder.clientHeight]), y = lat => Math.asinh(Math.tan(lat * Math.PI / 180)), [w, n] = FIELD[0], [e, s] = FIELD[2]; frame = { x: (a.lng - w) / (e - w), dx: (b.lng - a.lng) / (e - w) / holder.clientWidth, y: (y(n) - y(a.lat)) / (y(n) - y(s)), dy: (y(a.lat) - y(b.lat)) / (y(n) - y(s)) / holder.clientHeight } }
  function fall(now) {
    raf = 0
    const dt = Math.min(.05, (now - before) / 1000); before = now
    if (away || !shown.rain || !field.most || now - touched > 60000) return falling.clear()
    if (!frame) where()
    falling.draw(dt, (x, y) => field.at(frame.x + x * frame.dx, frame.y + y * frame.dy))
    if (!calm.matches) raf = requestAnimationFrame(fall)
  }
  function keep() { if (!raf && !away) { before = performance.now(); raf = requestAnimationFrame(fall) } }
  map.on('move', () => { frame = null; card() })
  let mine = false // whoever moved the map keeps that view, even if the window changes
  for (const type of ['wheel', 'dragstart', 'dblclick', 'movestart']) map.on(type, e => { if (e.originalEvent) mine = true })
  const touch = () => { touched = performance.now(); keep() }

  // ---- The van, which can also be dragged from here

  const small = el('canvas', { width: 132, height: 84 }), bubble = el('div', { class: 'here', hidden: true })
  const van = el('div', { class: 'van', role: 'img', 'aria-label': t`Tu lugar en el camino` }, small, bubble)
  function wash(dark) { const pen = small.getContext('2d'); pen.setTransform(1, 0, 0, 1, 0, 0); pen.clearRect(0, 0, 132, 84); pen.fillStyle = 'rgb(6 33 31 / .28)'; pen.beginPath(); pen.ellipse(60, 70, 44, 6, 0, 0, 7); pen.fill(); drawCar(pen, parked(() => 70, 60, 27), 27, dark) }
  wash(0)
  const carrier = new maplibregl.Marker({ element: van, anchor: 'bottom', offset: [0, 5] }).setLngLat([-93.1, 16.75])
  let lit = false, west = false, track = null
  function card() {
    if (bubble.hidden) return
    const p = map.project(carrier.getLngLat()), half = bubble.offsetWidth / 2
    bubble.style.setProperty('--shift', `${(clamp(p.x, half + 10, holder.clientWidth - half - 10) - p.x).toFixed(1)}px`)
    bubble.classList.toggle('below', p.y - 48 - bubble.offsetHeight < room(true).top - 30)
  }
  function here(at, on) {
    km = at.km
    if (!way) return
    const p = pointAt(way, km), next = pointAt(way, Math.min(way.long, km + way.long * .012)), d = next[0] - p[0]
    if (Math.abs(d) > .0004 && (d < 0) !== west) { west = d < 0; small.style.scale = west ? '-1 1' : '1 1' }
    carrier.setLngLat(p)
    if (on) {
      const level = at.air ? strength(at.air.mm) : 0, time = shortHour(Math.round(at.at / 300) * 300)
      put(bubble, el('b', {}, at.close ? at.stop.name : t`Cerca de ${at.stop.name}`), el('span', {}, at.air ? `${dot(time)} ${RAIN[level]}` : time))
    }
    bubble.hidden = !on
    card(); soon()
    if ((night > .5) !== lit) { lit = night > .5; wash(lit ? 1 : 0) }
  }
  for (const type of ['mousedown', 'touchstart']) van.addEventListener(type, e => e.stopPropagation(), { passive: true })
  van.addEventListener('pointerdown', e => {
    if (!e.isPrimary || e.button) return
    van.setPointerCapture(e.pointerId); van.classList.add('held')
    const rect = holder.getBoundingClientRect(), steps = 240
    track = Array.from({ length: steps + 1 }, (_, i) => { const p = map.project(pointAt(way, way.long * i / steps)); return [p.x, p.y] })
    let at = Math.round(km / way.long * steps)
    const move = e => { // the closest point of the road, without jumping to the other side of a curve
      const x = e.clientX - rect.left, y = e.clientY - rect.top + 14, look = (a, b) => { let best = at, least = Infinity; for (let i = Math.max(0, a); i <= Math.min(steps, b); i++) { const d = Math.hypot(track[i][0] - x, track[i][1] - y); if (d < least) { least = d; best = i } } return [best, least] }
      let [best, least] = look(at - 26, at + 26)
      if (least > 70) [best] = look(0, steps)
      if (best !== at) { at = best; onkm(way.long * at / steps) }
    }
    const end = () => { van.classList.remove('held'); van.removeEventListener('pointermove', move); onkm(null) }
    van.addEventListener('pointermove', move); van.addEventListener('pointerup', end, { once: true }); van.addEventListener('pointercancel', end, { once: true })
  })

  // ---- The trip

  function show(next, itsTrip, fresh) {
    way = next; trip = itsTrip; board = fresh; km = 0
    const events = way.events.map(id => board.events.find(e => e.event === id)).filter(Boolean), shut = way.shut ?? null
    const at = shut == null ? way.line.length : way.at.findIndex(k => k > shut)
    map.getSource('trip').setData(many(shut == null ? [line(way.line, { after: false })] : [line([...way.line.slice(0, at), pointAt(way, shut)], { after: false }), line([pointAt(way, shut), ...way.line.slice(at)], { after: true })]))
    map.getSource('others').setData(many(trip.ways.filter(w => w !== way).map(w => line(w.line, { i: trip.ways.indexOf(w) }))))
    map.getSource('block').setData(many(board.events.flatMap(e => e.lines.map(l => line(l, { state: e.state, vague: Boolean(e.vague) && e.state !== 'open' })))))
    dots(board.reach)
    const near = new Set(way.stops.map(s => s.name))
    map.getSource('places').setData(many(places().map(p => spot([p.lon, p.lat], { id: p.id, name: p.name, people: p.people, kind: p.kind ?? 'seat', worth: Math.max(p.people, WORTH[p.kind] ?? 0), size: Math.log10(Math.max(1000, p.people)), state: board.trips[p.id]?.state ?? 'none' }))))
    const rest = ['!', ['in', ['get', 'name'], ['literal', [...near]]]]
    map.setFilter('places', rest); map.setFilter('names', ['all', rest, SOME])
    map.setFilter('villages', ['all', ['match', ['get', 'class'], ['village', 'hamlet'], true, false], ['!', ['in', ['get', 'name'], ['literal', [...near, ...places().map(p => p.name)]]]]])
    marks.forEach(m => m.remove())
    marks = [
      ...board.events.map(e => new maplibregl.Marker({ element: el('div', { class: 'mark' }, el('button', { type: 'button', class: `sign ${e.state}`, 'aria-label': `${STATE[e.state]}: ${heard(e.where)}`, onclick: ev => { ev.stopPropagation(); events.includes(e) ? onsign(e) : tip(centre(e), STATE[e.state], [heard(e.where)], [link(e.url, e.source), `, ${when(e.published_at, board.now)}`]) } }, el('span', {}, icon(e.state, 20)))), anchor: 'center' }).setLngLat(centre(e))),
      ...board.reports.map(r => new maplibregl.Marker({ element: el('button', { type: 'button', class: 'told', 'aria-label': t`No oficial: ${heard(r.text)}, cerca de ${r.near}`, onclick: ev => { ev.stopPropagation(); tip(r.point, heard(r.text), [t`Cerca de ${r.near}. ${r.people === 1 ? t`Lo cuenta una persona` : t`Lo cuentan ${people(r.people)}`}, ${ago(r.at, board.now)}.`], [t`No es oficial.`]) } }, icon('said', 17)), offset: [-24, -10] }).setLngLat(r.point)),
      // The other ways can be taken from here
      ...trip.ways.filter(w => w !== way).map(w => new maplibregl.Marker({ element: el('button', { type: 'button', class: `route ${w.kind}`, 'aria-label': t`Ir ${nameInside(w.name)}, ${duration(w.minutes)}`, onclick: ev => { ev.stopPropagation(); onway(w) } }, w.kind === 'detour' || w.state === 'none' ? icon('sign', 16) : icon(w.state, 16), duration(w.minutes)) }).setLngLat(apart(w)[0])),
    ]
    pills = trip.ways.filter(w => w !== way).map((w, i) => ({ marker: marks[marks.length - trip.ways.length + 1 + i], spots: apart(w) }))
    if (!away) marks.forEach(m => m.addTo(map))
    carrier.setLngLat(way.line[0])
    guard(); tip(null); painted = null; hours(leaving); soon()
  }
  /** The points of another way, starting with the farthest one from this way: the first that can be seen gets its time. */
  function apart(other) {
    const mine = Array.from({ length: 40 }, (_, i) => pointAt(way, way.long * i / 39)), some = Array.from({ length: 41 }, (_, i) => pointAt(other, other.long * (.1 + .8 * i / 40)))
    return some.map(p => [Math.min(...mine.map(q => Math.hypot(p[0] - q[0], p[1] - q[1]))), p]).sort((a, b) => b[0] - a[0]).map(([, p]) => p)
  }
  let pills = [], guarded = ''
  function settle() {
    const free = room(), W = holder.clientWidth, H = holder.clientHeight
    for (const { marker, spots } of pills) marker.setLngLat(spots.find(p => { const q = map.project(p); return q.x > 58 && q.x < W - 58 && q.y > free.top - 10 && q.y < H - free.bottom + 40 }) ?? spots[0])
    guard()
  }
  /** Where a button is over the map no name is written. */
  function guard() {
    if (!way) return
    const list = [...board.events.map(e => spot(centre(e), { size: 'sign', anchor: 'bottom', offset: [0, 0] })), spot(way.line[0], { size: 'van', anchor: 'bottom', offset: [0, 4] })]
    if (!far) list.push(...board.reports.map(r => spot(r.point, { size: 'told', anchor: 'center', offset: [-24, -10] })), ...pills.map(p => spot(p.marker.getLngLat().toArray(), { size: 'pill', anchor: 'center', offset: [0, 0] })))
    const key = JSON.stringify(list)
    if (key !== guarded) { guarded = key; map.getSource('room').setData(many(list)) }
  }
  map.on('moveend', settle)
  const centre = e => e.point ?? e.lines[e.lines.length >> 1].at(-1)
  let lost = [] // the towns with a dot: the ones that the closures of now leave far, or the ones of a road that somebody asks about
  function dots(reach) { lost = reach?.towns ?? []; map.getSource('far').setData(many(lost.map((t, i) => spot(t.point, { i, size: Math.log10(Math.max(100, t.people)) })))) }
  // What was touched is told in a card with a fixed place: a balloon would end under the buttons
  const ring = new maplibregl.Marker({ element: el('div', { class: 'ring' }, el('i', {})) })
  let supposed = false, asking = 0
  /** A card about a point: a title, sentences or pieces, and who says so. `keep`: the towns of the road that was asked about stay on the map. */
  function tip(at, title, content, soft, keep) {
    ring.remove(); asking++
    if (supposed && !keep) { supposed = false; dots(board.reach) }
    if (!at) return ontip?.(null)
    ring.setLngLat(at).addTo(map)
    const card = ontip(el('b', {}, title), ...content.filter(Boolean).map(c => c instanceof Node ? c : el('p', {}, c)), el('p', { class: 'soft' }, ...[soft].flat()))
    // The card does not cover what it talks about
    const { x, y } = map.project(at), free = room(true)
    if (y < card.top - 20 && y > free.top - 20 || x > card.right + 20) return card
    map.panBy([0, y - (y < free.top ? free.top + 40 : card.top - 40)], { duration: calm.matches ? 0 : 480 })
    return card
  }
  /** What would change if the road closed where it was touched. */
  async function ask(at) {
    const title = t`Si se cierra aquí`, source = t`Es un cálculo para cualquier día: no dice que vaya a cerrarse.`
    tip(null); ring.setLngLat(at).addTo(map)
    let mine = asking
    const late = setTimeout(() => { if (mine === asking) { tip(at, title, [t`Calculando...`], source); mine = asking } }, 300)
    const found = await api(`/closure?lon=${at[0].toFixed(5)}&lat=${at[1].toFixed(5)}`).catch(error => ({ error }))
    clearTimeout(late)
    if (mine !== asking) return // something else was touched
    if (found.error) return tip(at, title, [found.error.status ? heard(found.error.message) : t`No pudimos calcularlo. Revisa tu conexión.`], source)
    const small = holder.clientWidth < 700 // the bars wait inside, so that the map can be seen
    const { reach, trips } = found, none = trips.filter(one => one.more_minutes == null), worst = trips.find(one => one.more_minutes > 4)
    dots(reach); supposed = true
    const tally = trips.length && `${trips.length === 1 ? t`Por aquí pasa un viaje desde Tuxtla.` : t`Por aquí pasan ${trips.length} viajes desde Tuxtla.`} ${none.length ? none.length === 1 ? t`Para ${none[0].name} no conocemos otro camino.` : t`Para ${none.length} de ellos no conocemos otro camino.` : worst ? t`El que más pierde es ${worst.name}: ${duration(worst.more_minutes)} más.` : trips.length === 1 ? t`Tiene otro camino que tarda parecido.` : t`Tienen otro camino que tarda parecido.`}`
    const more = [reach && farRows(reach.towns.slice(0, 3)), tally && el('p', {}, tally)].filter(Boolean)
    const card = tip(found.point, title, [heard(found.where), ...reach ? farText(reach).slice(0, 1) : [t`Ninguna localidad queda 20 minutos o más lejos de su pueblo grande: hay otros caminos cerca.`],
      ...reach && small ? [el('details', {}, el('summary', {}, t`Cuánto más tardarían`), ...more)] : more], source, true)
    // The towns it speaks of are seen beside the card
    const points = [found.point, ...lost.map(town => town.point)], free = room(true), W = holder.clientWidth, H = holder.clientHeight
    const seen = p => { const { x, y } = map.project(p); return x > 8 && x < W - 8 && y > free.top - 24 && y < H - free.bottom + 60 && !(x < card.right + 8 && y > card.top - 8) }
    if (!points.every(seen)) map.fitBounds(points.reduce((b, p) => b.extend(p), new maplibregl.LngLatBounds()), { padding: small ? { top: free.top, left: 34, right: 40, bottom: H - card.top + 22 } : { ...free, left: card.right + 40 }, duration: calm.matches ? 0 : 900, maxZoom: Math.max(9, map.getZoom()) })
  }
  /** The point of a line that is closest to the finger. */
  function snap(e, lines) {
    let best = null, least = Infinity
    for (const f of lines) for (const part of f.geometry.type === 'LineString' ? [f.geometry.coordinates] : f.geometry.coordinates) part.forEach((p, i) => {
      if (!i) return
      const a = map.project(part[i - 1]), b = map.project(p), dx = b.x - a.x, dy = b.y - a.y, t = clamp(((e.point.x - a.x) * dx + (e.point.y - a.y) * dy) / (dx * dx + dy * dy || 1), 0, 1), d = Math.hypot(a.x + dx * t - e.point.x, a.y + dy * t - e.point.y)
      if (d < least) { least = d; best = [mix(part[i - 1][0], p[0], t), mix(part[i - 1][1], p[1], t)] }
    })
    return best
  }

  const under = (e, layers) => map.queryRenderedFeatures([[e.point.x - 13, e.point.y - 13], [e.point.x + 13, e.point.y + 13]], { layers: layers.filter(id => map.getLayoutProperty(id, 'visibility') !== 'none') })
  const closest = (e, found) => found.map(f => { const p = map.project(f.geometry.coordinates); return [Math.hypot(p.x - e.point.x, p.y - e.point.y), f] }).sort((a, b) => a[0] - b[0])[0]?.[1]
  map.on('click', e => {
    const town = closest(e, under(e, ['far'])), risk = closest(e, under(e, ['risks'])), place = closest(e, under(e, ['places']).concat(under(e, ['names']))), other = under(e, ['others'])[0]
    if (risk) {
      const { kind, i } = risk.properties, r = network[kind][i], rain = forecast(), mm = rain?.municipalities[r.in]?.rain_mm[Math.floor((moment() - rain.from) / 3600)]
      const wet = strength(mm) > 1 ? ' ' + t`A la hora del mapa, el SMN pronostica ahí ${RAIN[strength(mm)].toLowerCase()}.` : ''
      return kind === 'floods' ? tip(r.point, t`Punto inundable`, [t`${r.water.replace('Arroyo S/N', t`Arroyo sin nombre`)}, cerca de ${r.name}.` + wet], [t`Atlas Nacional de Riesgos, 2018. Dice dónde se ha inundado, no si hoy hay agua.`])
        : tip(r.point, t`Zona de derrumbe`, [t`Registrada en este tramo de la carretera.` + wet], [t`SCT e IMT, 2011. Dice dónde se ha caído el cerro, no si hoy hay peligro.`])
    }
    if (town) {
      const at = lost[town.properties.i], shut = board.events.filter(e => e.state === 'closed' && !e.vague), where = shut.length === 1 && heard(shut[0].where).split(/, (?:entre|between) /)[0]
      const nearest = at.after == null || at.after_town === at.town ? t`Su pueblo grande es ${at.town}.` : supposed ? t`Hoy le queda cerca ${at.town}; con el cierre, ${at.after_town}.` : t`Antes le quedaba cerca ${at.town}; ahora, ${at.after_town}.`
      return tip(at.point, at.name, [supposed ? t`Si se cierra ahí, su camino se alarga:` : where ? t`El cierre no es aquí, es en ${where}. Por eso su camino se alarga:` : t`El cierre no es aquí, pero su camino se alarga:`, farRows([{ ...at, name: t`A un pueblo grande` }]),
        `${people(at.people)}. ${nearest}` + (at.dirt != null && at.dirt < (at.after ?? 1e9) - 4 ? ' ' + t`Por terracería, ${at.dirt} min.` : '')], t`Pueblo grande: 10,000 habitantes o más. Es un cálculo con el mapa de INEGI, no un reporte.`, true)
    }
    if (shown.weak) { const at = snap(e, under(e, ['weak'])) ?? snap(e, under(e, ['trip', 'after', 'others', 'roads'])); if (at) return ask(at) }
    if (place && place.properties.id !== trip?.id) return onplace(place.properties.id)
    if (other) return onway(trip.ways[other.properties.i])
    tip(null)
  })
  for (const id of ['places', 'names', 'others', 'risks', 'far', 'weak']) { map.on('mouseenter', id, () => { map.getCanvas().style.cursor = 'pointer' }); map.on('mouseleave', id, () => { map.getCanvas().style.cursor = '' }) }

  // ---- Clouds from the satellite

  let sky = null, playing = 0
  async function clouds(on, say) {
    clearInterval(playing)
    if (!on) { sky?.frames.forEach((_, i) => map.setLayoutProperty('sky' + i, 'visibility', 'none')); return }
    sky ??= await api('/sky').catch(() => null)
    if (!sky?.frames.length) { sky = null; return say(null) }
    sky.frames.forEach((time, i) => {
      if (map.getSource('sky' + i)) return map.setLayoutProperty('sky' + i, 'visibility', 'visible')
      map.addSource('sky' + i, { type: 'raster', tiles: [sky.tiles.replace('{time}', time)], tileSize: 256, maxzoom: sky.max_zoom, attribution: sky.credit })
      map.addLayer({ id: 'sky' + i, type: 'raster', source: 'sky' + i, paint: { 'raster-opacity': 0, 'raster-opacity-transition': { duration: 260 }, 'raster-fade-duration': 0 } }, 'roads-edge')
    })
    const last = sky.frames.length - 1, turn = i => { sky.frames.forEach((_, k) => map.setPaintProperty('sky' + k, 'raster-opacity', k === i ? .84 : 0)); say(Date.parse(sky.frames[i]) / 1000, i, sky.frames.length) }
    turn(last)
    if (calm.matches) return
    let i = -1, laps = 0 // three laps and it rests on the newest one
    playing = setInterval(() => { i = i >= last ? (laps++, 0) : i + 1; turn(i); if (laps >= 2 && i === last) clearInterval(playing) }, 600)
  }
  /** What is painted: { rain, clouds, risks, weak } */
  function layers(next, say) {
    const before = shown
    shown = { ...next }
    for (const [id, on] of [['rain', shown.rain], ['risks', shown.risks], ['risks-wet', shown.risks], ['weak', shown.weak], ['weak-edge', shown.weak]]) map.setLayoutProperty(id, 'visibility', on ? 'visible' : 'none')
    if (before.clouds !== shown.clouds) clouds(shown.clouds, say)
    tip(null); painted = null; soon(); touch()
  }

  return {
    map, show, here, hours, layers, touch, tip,
    get mine() { return mine },
    hour(at) { leaving = at; soon() },
    rained() { painted = null; soon() }, // there is a newer forecast
    /** While the landscape is in front nothing is painted here; when it wakes up it takes the hour that was chosen there. */
    sleep() { asleep = true },
    wake(at) { asleep = false; leaving = at; hours(at); soon() },
    /** Fits the trip, or the whole state, in the free part of the window. */
    frame(whole, ms = 900) {
      for (const id of ['towns', 'stops']) map.setFilter(id, whole ? ['get', 'end'] : null)
      box.classList.toggle('far', far = whole)
      hours(asked)
      mine = false
      map.fitBounds(corners(trip, whole), { padding: room(whole), duration: calm.matches ? 0 : ms, maxZoom: 13 })
    },
    /** Fits some places in the free part of the window. */
    look(points) { mine = true; map.fitBounds(points.reduce((b, p) => b.extend(p), new maplibregl.LngLatBounds()), { padding: room(), duration: calm.matches ? 0 : 1100, maxZoom: 11 }) },
    near(point) { map.flyTo({ center: point, zoom: Math.max(11, map.getZoom()), padding: room(), duration: calm.matches ? 0 : 1300 }) },
    zoom(by) { mine = true; map.easeTo({ zoom: map.getZoom() + by, duration: calm.matches ? 0 : 320 }) },
    project: points => points.map(p => { const q = map.project(p); return [q.x, q.y] }),
    /** The road of the trip appears when the wire arrives, and leaves with it. */
    reveal(on) {
      away = !on; touched = performance.now()
      for (const [id, what, much] of OWN) map.setPaintProperty(id, what, on ? much : 0) // hidden layers would have to be built again
      if (on) { [...marks, carrier].forEach(m => m.addTo(map)); keep() } else { [...marks, carrier].forEach(m => m.remove()); tip(null); falling.clear() }
    },
    pause(on) { away = on; if (!on) touch(); else falling.clear() },
    resize() { map.resize(); falling.resize(holder.clientWidth, holder.clientHeight); frame = null },
    /** Resolves when what is needed has been painted. */
    settled: () => map.loaded() && !map.isMoving() ? Promise.resolve() : new Promise(done => { map.once('idle', done); setTimeout(done, 1500) }),
    label: () => ({ at: moment(), most: field.most, wet: Boolean(soaked) }),
  }
}
