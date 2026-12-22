// Finding a place among all of them: forgives accents, similar sounds and slips of the finger. It works in the phone.

const SMALL = new Set(['de', 'del', 'la', 'las', 'los', 'el', 'y'])
const fold = s => s.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim()
const sound = s => fold(s).replace(/h/g, '').replace(/v/g, 'b').replace(/qu(?=[ei])/g, 'k').replace(/c(?=[ei])/g, 's')
  .replace(/[cq]/g, 'k').replace(/[zx]/g, 's').replace(/ll/g, 'y').replace(/g(?=[ei])/g, 'j').replace(/(.)\1/g, '$1')

function edits(a, b, max) { // slips between two words: a letter missing, added, changed or swapped
  if (Math.abs(a.length - b.length) > max) return max + 1
  let before = [], last = Array.from({ length: b.length + 1 }, (_, i) => i)
  for (let i = 1; i <= a.length; i++) {
    const row = [i]
    for (let j = 1; j <= b.length; j++) {
      let v = Math.min(last[j] + 1, row[j - 1] + 1, last[j - 1] + (a[i - 1] !== b[j - 1]))
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) v = Math.min(v, before[j - 2] + 1)
      row.push(v)
    }
    if (Math.min(...row) > max) return max + 1
    before = last; last = row
  }
  return last[b.length]
}

function score(place, q, s) { // 100 the same, 90 starts, 80 a word starts, 60 contains, 55 sounds the same, 30 or 20 with slips
  const best = place.keys.reduce((top, k) => Math.max(top,
    k === q ? 100 : k.startsWith(q) || k.replaceAll(' ', '').startsWith(q.replaceAll(' ', '')) ? 90
    : k.split(' ').some(w => !SMALL.has(w) && w.startsWith(q)) ? 80 : q.length > 2 && k.includes(q) ? 60 : 0), 0)
  if (best || q.length < 3 || !s) return best
  if (place.sounds.some(k => k.startsWith(s) || k.split(' ').some(w => w.startsWith(s)))) return 55
  if (q.length < 4) return 0
  const max = s.length < 8 ? 1 : 2
  const least = Math.min(...place.sounds.flatMap(k => [k, ...k.split(' ')]).filter(w => w.length > 3)
    .flatMap(w => [w, w.slice(0, s.length), w.slice(0, s.length + 1)]).map(w => edits(s, w, max)))
  return least <= max ? 40 - least * 10 : 0
}

export const prepare = places => places.map(p => { // as /api/places gives them
  const keys = [p.name, ...p.also.split(',')].map(fold).filter(Boolean)
  return { ...p, keys, sounds: [...new Set(keys.map(sound))] }
})
export function find(places, text, max = 8) { // under 50 points the screen asks "did you mean...?"
  const q = fold(text), s = sound(text)
  return q ? places.map(p => ({ place: p, points: score(p, q, s) })).filter(r => r.points)
    .sort((a, b) => b.points - a.points || b.place.people - a.place.people).filter((r, _, all) => r.points >= 50 || all[0].points < 50).slice(0, max) : []
}
