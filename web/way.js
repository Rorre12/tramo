// A way to a place, measured in kilometres from its start, and what is found along it: heights, towns, sun and rain.
import { clamp, mix, smooth } from './motion.js'
import { t as say } from './words.js'

const RAD = Math.PI / 180
const HOUR = 3600
export const AHEAD = 72

const apart = ([x1, y1], [x2, y2]) => Math.hypot((x2 - x1) * RAD * Math.cos((y1 + y2) / 2 * RAD), (y2 - y1) * RAD) * 6371

/** Prepares a way of /api/trips so that everything can be asked by kilometre. */
export function prepare(way) {
  let km = 0
  const raw = way.line.map((p, i) => i ? (km += apart(way.line[i - 1], p)) : 0)
  way.long = way.relief.at(-1)[0]
  way.at = raw.map(k => k * way.long / (km || 1))
  way.stops.forEach((s, i) => Object.assign(s, { i, weather: way.weather.stops[i] }))
  way.stops.at(-1).km = way.long
  for (const s of way.stops) if (s.weather) s.weather.cover = s.weather.sky.map(cover)
  const from = way.stops.map(s => s.weather?.wind_from.find(d => d != null)).filter(d => d != null)
  way.breeze = from.length ? (from[from.length >> 1] + 180) * RAD : 0 // where the wind goes
  way.top = way.relief.reduce((a, b) => b[1] > a[1] ? b : a)
  return way
}

/** Reads a sorted list of rows between two of them. */
export function between(rows, x, key = 0, value = 1) {
  let low = 0, high = rows.length - 1
  if (x <= rows[0][key]) return rows[0][value]
  if (x >= rows[high][key]) return rows[high][value]
  while (high - low > 1) { const half = (low + high) >> 1; rows[half][key] <= x ? low = half : high = half }
  const a = rows[low], b = rows[high]
  return mix(a[value], b[value], (x - a[key]) / (b[key] - a[key] || 1))
}
export const heightAt = (way, km) => between(way.relief, km)
export const minuteAt = (way, km) => between(way.stops, km, 'km', 'minutes')
export const nearest = (way, km) => way.stops.reduce((a, b) => Math.abs(b.km - km) < Math.abs(a.km - km) ? b : a)

/** The kilometre where you are after some minutes. */
export const kmAfter = (way, minutes) => between(way.stops, minutes, 'minutes', 'km')

export function pointAt(way, km) {
  let low = 0, high = way.at.length - 1
  while (high - low > 1) { const half = (low + high) >> 1; way.at[half] <= km ? low = half : high = half }
  const t = clamp((km - way.at[low]) / (way.at[high] - way.at[low] || 1), 0, 1)
  return way.line[low].map((v, i) => mix(v, way.line[high][i], t))
}
export function kmOf(way, point) {
  let best = 0, least = Infinity
  way.line.forEach((p, i) => { const d = apart(p, point); if (d < least) { least = d; best = i } })
  return way.at[best]
}
/** The corners of what the map has to show: the whole state, or all the ways of a trip. */
export function corners(trip, whole) {
  if (whole) return [[-94.14, 14.53], [-90.37, 17.99]]
  const all = trip.ways.flatMap(w => w.line), x = all.map(p => p[0]), y = all.map(p => p[1])
  return [[Math.min(...x), Math.min(...y)], [Math.max(...x), Math.max(...y)]]
}
/** Whether a place is after a closure: nobody knows at what time you would get there. */
export const beyond = (way, km) => way.state === 'closed' && way.shut != null && km > way.shut
/** Where a notice is on this way, or null if it is on another road. */
export function kmOfEvent(way, event) {
  const line = event.lines[event.lines.length >> 1], point = event.point ?? line[line.length >> 1], km = kmOf(way, point)
  return apart(pointAt(way, km), point) < 1.5 ? km : null
}

// ---- Forecast. Every hour of the SMN is a value for that whole hour: the drawing only softens the change.

const COVER = [[/despejado/i, 0], [/poco/i, .3], [/medio/i, .58], [/tormenta|lluvia|llov/i, 1], [/nublado|cubierto/i, .92]]
const cover = sky => sky == null ? null : COVER.find(([word]) => word.test(sky))?.[1] ?? .5

/** The value of an hourly list at a moment. blend: minutes over which one hour turns into the next. */
export function hourly(list, from, at, blend = 12) {
  const h = (at - from) / HOUR, i = Math.floor(h), here = list[i]
  if (here == null) return null
  const part = (h - i) * 60, next = list[i + 1], before = list[i - 1]
  if (part > 60 - blend && next != null) return mix(here, next, smooth(60 - blend, 60 + blend, part))
  if (part < blend && before != null) return mix(before, here, smooth(-blend, blend, part))
  return here
}
/** What the forecast says for a town at a moment, exactly as published. */
export function hourOf(way, stop, at) {
  const i = Math.floor((at - way.weather.from) / HOUR), w = stop.weather
  if (!w || w.rain_chance[i] == null) return null
  return { chance: w.rain_chance[i], mm: w.rain_mm[i], temp: w.temp[i], sky: w.sky[i], wind: w.wind[i], from: w.wind_from[i], humidity: w.humidity[i] }
}
/** The same for drawing: it changes little by little, with the hour and with the road. */
export function airAt(way, km, at) {
  const s = way.stops
  let i = s.findIndex(p => p.km >= km)
  i = i < 0 ? s.length - 1 : Math.max(1, i)
  const a = s[i - 1], b = s[i], t = clamp((km - a.km) / (b.km - a.km || 1), 0, 1)
  const read = field => {
    const get = p => { const list = p.weather?.[field]; return list ? hourly(list, way.weather.from, at) : null }
    const x = get(a), y = get(b)
    return x == null ? y : y == null ? x : mix(x, y, t)
  }
  return { mm: read('rain_mm'), chance: read('rain_chance'), cover: read('cover'), humidity: read('humidity'), wind: read('wind') }
}
/** Every town with the moment you go by and what the forecast says for that hour. */
export const passing = (way, leaving) => way.stops.map(s => {
  const at = leaving + s.minutes * 60
  return { ...s, at, air: hourOf(way, s, at) }
})

/** The places where the hill has fallen or the water has risen with moderate or heavy rain at the hour you go by, together
    if they are near the same town. Two facts side by side: it does not say that it will happen. */
export function risks(way, leaving) {
  const found = []
  for (const kind of ['slides', 'floods']) for (const p of way[kind]) {
    const at = leaving + p.minutes * 60, mm = way.weather.risky[p.forecast]?.[Math.floor((at - way.weather.from) / HOUR)]
    if (!(strength(mm) > 1)) continue
    const near = nearest(way, p.km).name, last = found.at(-1)
    if (last?.kind === kind && last.near === near) { last.count++; last.mm = Math.max(last.mm, mm) } else found.push({ kind, near, count: 1, mm, at, km: p.km })
  }
  return found.sort((a, b) => a.at - b.at)
}

/** The World Meteorological Organization calls it heavy from 10 mm in an hour and moderate from 2.5. */
export const strength = mm => mm >= 10 ? 3 : mm >= 2.5 ? 2 : mm > 0 ? 1 : 0
export const RAIN = [say`Sin lluvia`, say`Lluvia ligera`, say`Lluvia moderada`, say`Lluvia fuerte`]

/** What a way is like at an hour of departure: its highest point, its longest way down, its coldest and hottest towns
    and where the sun sets or rises on whoever drives it. */
export function nature(way, leaving) {
  const felt = passing(way, leaving).filter(s => s.air?.temp != null).sort((a, b) => a.air.temp - b.air.temp)
  let high = way.relief[0], down = { from: high, to: high }
  for (const here of way.relief) {
    if (here[1] > high[1]) high = here
    if (high[1] - here[1] > down.from[1] - down.to[1]) down = { from: high, to: here }
  }
  const bright = minutes => !isDark(leaving + minutes * 60), first = bright(0)
  let turn = null
  for (let m = 1; m <= way.minutes && !turn; m++) if (bright(m) !== first) turn = { sets: first, at: leaving + m * 60, near: nearest(way, kmAfter(way, m)) }
  return { top: { height: way.top[1], near: nearest(way, way.top[0]) }, down: { fall: down.from[1] - down.to[1], long: down.to[0] - down.from[0], from: nearest(way, down.from[0]), to: nearest(way, down.to[0]) },
    cold: felt[0] ?? null, hot: felt.at(-1) ?? null, turn, dark: !first && !turn }
}

// ---- Sun and moon

/** Sunrise and sunset (NOAA's formula, a couple of minutes off at most). */
export function sun(seconds, lat = 16.9, lon = -93.1) {
  const midnight = Math.floor((seconds - 6 * HOUR) / 86400) * 86400 + 6 * HOUR
  const day = Math.floor((midnight - Date.UTC(new Date(seconds * 1000).getUTCFullYear(), 0, 0) / 1000) / 86400)
  const g = 2 * Math.PI / 365 * (day - 1)
  const eq = 229.18 * (.000075 + .001868 * Math.cos(g) - .032077 * Math.sin(g) - .014615 * Math.cos(2 * g) - .040849 * Math.sin(2 * g))
  const d = .006918 - .399912 * Math.cos(g) + .070257 * Math.sin(g) - .006758 * Math.cos(2 * g) + .000907 * Math.sin(2 * g)
  const half = Math.acos(Math.cos(90.833 * RAD) / (Math.cos(lat * RAD) * Math.cos(d)) - Math.tan(lat * RAD) * Math.tan(d)) / RAD
  const noon = midnight + (720 - 4 * lon - eq - 360) * 60
  return { rise: noon - half * 240, set: noon + half * 240, noon, tilt: d }
}
const LAT = 16.9 * RAD, LON = -93.1
/** Something in the sky, from how far it is from its highest point (angle) and from the equator (tilt), in radians:
    its height over the horizon in degrees, and its side, which goes from -1 when it rises to 1 when it sets. */
const above = (angle, tilt) => ({
  height: Math.asin(Math.sin(LAT) * Math.sin(tilt) + Math.cos(LAT) * Math.cos(tilt) * Math.cos(angle)) / RAD,
  side: angle / Math.acos(-Math.tan(LAT) * Math.tan(tilt)),
})
let known = { day: null }
/** Where the sun is, and whether the day is still rising. */
export function sunAt(seconds) {
  const day = Math.floor((seconds - 6 * HOUR) / 86400)
  if (known.day !== day) known = { day, ...sun(seconds) }
  const angle = (seconds - known.noon) / 240 * RAD
  return { ...above(angle, known.tilt), morning: angle < 0, rise: known.rise, set: known.set }
}
export const isDark = seconds => { const s = sunAt(seconds); return seconds < s.rise - 1200 || seconds > s.set + 1200 }
/** Where the moon is (the largest terms of Meeus' Astronomical Algorithms, chapter 47: about half a degree off at most).
    age goes from 0, new, to .5, full. lean is how much its face is turned: it rises lying on one side and sets on the other. */
export function moonAt(seconds) {
  const d = seconds / 86400 - 10957.5, sin = degrees => Math.sin(degrees * RAD), cos = degrees => Math.cos(degrees * RAD) // days since the year 2000
  const year = 357.5291 + .98560028 * d, month = 134.9634 + 13.06499295 * d, apart = 297.8502 + 12.19074912 * d, node = 93.2721 + 13.22935024 * d
  const sunny = 280.4665 + .98564736 * d + 1.915 * sin(year)
  const lon = 218.3164 + 13.17639648 * d + 6.289 * sin(month) + 1.274 * sin(2 * apart - month) + .658 * sin(2 * apart) + .214 * sin(2 * month) - .186 * sin(year) - .114 * sin(2 * node)
  const lat = 5.128 * sin(node) + .281 * sin(month + node) + .278 * sin(month - node) + .173 * sin(2 * apart - node), axis = 23.4393
  const right = Math.atan2(cos(axis) * cos(lat) * sin(lon) - sin(axis) * sin(lat), cos(lat) * cos(lon)), tilt = Math.asin(sin(axis) * cos(lat) * sin(lon) + cos(axis) * sin(lat))
  const turn = (280.46062 + 360.98564737 * d + LON) * RAD - right, seen = above(Math.atan2(Math.sin(turn), Math.cos(turn)), tilt)
  return { ...seen, age: (((lon - sunny) / 360) % 1 + 1) % 1, lean: clamp(seen.side, -1, 1) * (Math.PI / 2 - LAT) }
}
