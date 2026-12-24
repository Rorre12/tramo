// The QR code of a short link: byte mode, correction M, versions 1 to 6 (up to 106 letters). Without libraries.
const EXP = [], LOG = []
for (let i = 0, x = 1; i < 255; i++) { EXP[i] = x; LOG[x] = i; x <<= 1; if (x & 256) x ^= 0x11d }
const times = (a, b) => a && b ? EXP[(LOG[a] + LOG[b]) % 255] : 0
const BLOCKS = [null, [10, 1, 16], [16, 1, 28], [26, 1, 44], [18, 2, 32], [24, 2, 43], [16, 4, 27]] // correction per block, blocks, data per block
const MASKS = [(x, y) => (x + y) % 2, (x, y) => y % 2, x => x % 3, (x, y) => (x + y) % 3, (x, y) => ((y >> 1) + Math.floor(x / 3)) % 2, (x, y) => x * y % 2 + x * y % 3, (x, y) => (x * y % 2 + x * y % 3) % 2, (x, y) => ((x + y) % 2 + x * y % 3) % 2]

function correction(data, n) {
  let poly = [1]
  for (let i = 0; i < n; i++) { const next = [...poly, 0]; poly.forEach((c, k) => { next[k + 1] ^= times(c, EXP[i]) }); poly = next }
  const rest = [...data, ...Array(n).fill(0)]
  for (let i = 0; i < data.length; i++) { const f = rest[i]; if (f) poly.forEach((c, k) => { rest[i + k] ^= times(c, f) }) }
  return rest.slice(data.length)
}

/** The grid: a list of rows with 1 where it is black. */
export function qr(text) {
  const bytes = new TextEncoder().encode(text), v = BLOCKS.findIndex(b => b && bytes.length + 2 <= b[1] * b[2])
  if (v < 0) throw new Error('The link is too long')
  const [ec, count, size] = BLOCKS[v], cap = count * size, bits = [], push = (value, n) => { for (let i = n - 1; i >= 0; i--) bits.push(value >> i & 1) }
  push(4, 4); push(bytes.length, 8); bytes.forEach(b => push(b, 8)); push(0, Math.min(4, cap * 8 - bits.length)); while (bits.length % 8) bits.push(0)
  const data = []
  for (let i = 0; i < bits.length; i += 8) data.push(parseInt(bits.slice(i, i + 8).join(''), 2))
  for (let pad = 0xec; data.length < cap; pad ^= 0xfd) data.push(pad)
  const blocks = Array.from({ length: count }, (_, i) => data.slice(i * size, (i + 1) * size)), checks = blocks.map(b => correction(b, ec))
  const mixed = (list, n) => Array.from({ length: n }, (_, i) => list.map(b => b[i])).flat()
  const stream = [...mixed(blocks, size), ...mixed(checks, ec)].flatMap(b => [7, 6, 5, 4, 3, 2, 1, 0].map(i => b >> i & 1))

  const n = 17 + 4 * v, base = Array.from({ length: n }, () => Array(n).fill(null)), set = (g, x, y, on) => { if (x >= 0 && y >= 0 && x < n && y < n) g[y][x] = on ? 1 : 0 }
  for (const [cx, cy] of [[3, 3], [n - 4, 3], [3, n - 4]]) for (let y = -4; y <= 4; y++) for (let x = -4; x <= 4; x++) { const d = Math.max(Math.abs(x), Math.abs(y)); set(base, cx + x, cy + y, d !== 2 && d !== 4) }
  if (v > 1) for (let y = -2; y <= 2; y++) for (let x = -2; x <= 2; x++) set(base, n - 7 + x, n - 7 + y, Math.max(Math.abs(x), Math.abs(y)) !== 1)
  for (let i = 8; i < n - 8; i++) { set(base, i, 6, i % 2 === 0); set(base, 6, i, i % 2 === 0) }
  const format = (g, mask) => {
    let rest = mask
    for (let i = 0; i < 10; i++) rest = rest << 1 ^ (rest >> 9) * 0x537
    const bits = (mask << 10 | rest) ^ 0x5412, bit = i => bits >> i & 1
    for (let i = 0; i < 6; i++) set(g, 8, i, bit(i))
    set(g, 8, 7, bit(6)); set(g, 8, 8, bit(7)); set(g, 7, 8, bit(8))
    for (let i = 9; i < 15; i++) set(g, 14 - i, 8, bit(i))
    for (let i = 0; i < 8; i++) set(g, n - 1 - i, 8, bit(i))
    for (let i = 8; i < 15; i++) set(g, 8, n - 15 + i, bit(i))
    set(g, 8, n - 8, 1)
  }
  format(base, 0)
  const fixed = base.map(r => r.map(c => c !== null))
  let k = 0, up = true
  for (let right = n - 1; right > 0; right -= 2) {
    if (right === 6) right = 5
    for (let i = 0; i < n; i++) for (const x of [right, right - 1]) { const y = up ? n - 1 - i : i; if (!fixed[y][x]) base[y][x] = stream[k++] ?? 0 }
    up = !up
  }
  let best = null, least = Infinity
  MASKS.forEach((mask, i) => {
    const g = base.map((r, y) => r.map((c, x) => fixed[y][x] ? c : c ^ (mask(x, y) === 0 ? 1 : 0)))
    format(g, i)
    const bad = penalty(g)
    if (bad < least) { least = bad; best = g }
  })
  return best
}
/** How hard it would be to read: long lines, squares, drawings that look like a corner and too much black. */
function penalty(g) {
  const n = g.length, rows = [...g.map(r => r.join('')), ...g.map((_, x) => g.map(r => r[x]).join(''))]
  let bad = 0
  for (const row of rows) { for (const run of row.match(/0{5,}|1{5,}/g) ?? []) bad += run.length - 2; for (let i = 0; i + 11 <= n; i++) if (/^(10111010000|00001011101)$/.test(row.slice(i, i + 11))) bad += 40 }
  for (let y = 1; y < n; y++) for (let x = 1; x < n; x++) if (g[y][x] === g[y - 1][x] && g[y][x] === g[y][x - 1] && g[y][x] === g[y - 1][x - 1]) bad += 3
  return bad + Math.floor(Math.abs(g.flat().reduce((a, b) => a + b, 0) / (n * n) * 100 - 50) / 5) * 10
}
/** The same code as one path of squares of side 1, for a drawing or for a canvas. */
export const squares = grid => grid.flatMap((row, y) => row.map((on, x) => on ? `M${x} ${y}h1v1h-1z` : '')).join('')
