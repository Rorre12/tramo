// The colours of the landscape for any height of the sun, with dawns and sunsets of their own.
// They are mixed in OKLab, so that going from blue to orange does not pass through grey.
import { clamp, mix, smooth } from './motion.js'

// Sky from the top to the horizon (5), ridges from far to near (3), the mountain of the trip (crest and foot),
// the plants in front and the mist.
export const ROWS = 12
const PHASES = {
  morning: [
    [-14, '#07141f #0b2230 #12343f #1c4a50 #2f6a66 #2a615f #215354 #184346 #0a2826 #123f39 #04110f #2f6a66'],
    [-6, '#10233f #2b3f63 #6f6a86 #d99a7a #ffcf8a #cfa184 #a28478 #687470 #0b302c #1a5248 #061a18 #d9b08a'],
    [1.5, '#4b7ea6 #93b3bf #f0cfa8 #ffc46b #ffe2a6 #e6c896 #b9af8c #6f9682 #0f4a40 #1d6a58 #08271f #ffe2a6'],
    [13, '#4a97c6 #8ec4d8 #cfe3dc #f2ead0 #fff0cf #d9dfc6 #a8c3aa #649a86 #0f4f42 #247461 #093126 #f7ecd2'],
    [26, '#3f9fcf #7cc3e0 #b9e0e6 #e2f0ea #f6f3e2 #cfe2d6 #9cc4b6 #5a9c8b #0f5244 #2a7d68 #0a3a30 #eef4ea'],
  ],
  evening: [
    [-14, '#07141f #0b2230 #12343f #1c4a50 #2f6a66 #2a615f #215354 #184346 #0a2826 #123f39 #04110f #2f6a66'],
    [-6, '#16263f #343a62 #6d4c6b #b0605a #e08a4e #a86a55 #7c5452 #50464a #072520 #0f4a40 #02100e #b4735a'],
    [-.5, '#2a3c63 #7d5a78 #d8603f #ff8a2a #ffb429 #ee9a35 #c67239 #7f5746 #03201c #0a5a49 #000f0d #ff9a3a'],
    [7, '#5a93b5 #a9bfb6 #f3d49b #ffbe55 #ff9d3c #e8953f #be8648 #6e7f5c #0c4238 #1c6650 #06241d #ffc978'],
    [17, '#4a99c4 #95c6d4 #dbe4cf #f6e6b8 #ffe0a0 #dfd3a6 #abb990 #64907a #0e4d40 #257259 #092f25 #fbe6b4'],
    [26, '#3f9fcf #7cc3e0 #b9e0e6 #e2f0ea #f6f3e2 #cfe2d6 #9cc4b6 #5a9c8b #0f5244 #2a7d68 #0a3a30 #eef4ea'],
  ],
}

const linear = v => v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4
const encoded = v => v <= .0031308 ? 12.92 * v : 1.055 * v ** (1 / 2.4) - .055
function lab(hex) {
  const [r, g, b] = [1, 3, 5].map(i => linear(parseInt(hex.slice(i, i + 2), 16) / 255))
  const l = Math.cbrt(.4122214708 * r + .5363325363 * g + .0514459929 * b), m = Math.cbrt(.2119034982 * r + .6806995451 * g + .1073969566 * b), s = Math.cbrt(.0883024619 * r + .2817188376 * g + .6299787005 * b)
  return [.2104542553 * l + .793617785 * m - .0040720468 * s, 1.9779984951 * l - 2.428592205 * m + .4505937099 * s, .0259040371 * l + .7827717662 * m - .808675766 * s]
}
export function rgb([L, a, b]) { // OKLab to sRGB from 0 to 255
  const l = (L + .3963377774 * a + .2158037573 * b) ** 3, m = (L - .1055613458 * a - .0638541728 * b) ** 3, s = (L - .0894841775 * a - 1.291485548 * b) ** 3
  return [4.0767416621 * l - 3.3077115913 * m + .2309699292 * s, -1.2684380046 * l + 2.6097574011 * m - .3413193965 * s, -.0041960863 * l - .7034186147 * m + 1.707614701 * s]
    .map(v => Math.round(255 * clamp(encoded(clamp(v, 0, 1)), 0, 1)))
}
const blend = (a, b, t) => [mix(a[0], b[0], t), mix(a[1], b[1], t), mix(a[2], b[2], t)]
for (const list of Object.values(PHASES)) for (const phase of list) phase[1] = phase[1].split(' ').map(lab)

// One table for the morning and one for the evening, a row every half degree: looking up is all there is to do per frame.
const LOW = -14, HIGH = 26, STEP = .5, ENTRIES = (HIGH - LOW) / STEP + 1
const table = list => Array.from({ length: ENTRIES }, (_, i) => {
  const e = LOW + i * STEP, k = Math.max(1, list.findIndex(p => p[0] >= e)), [a, b] = [list[k - 1], list[k]], t = clamp((e - a[0]) / (b[0] - a[0]), 0, 1)
  return a[1].map((c, n) => blend(c, b[1][n], t))
})
const TABLE = { morning: table(PHASES.morning), evening: table(PHASES.evening) }

/** The 12 colours, in OKLab, for a height of the sun. */
export function tones({ height, morning }) {
  const p = (clamp(height, LOW, HIGH) - LOW) / STEP, i = Math.min(ENTRIES - 2, Math.floor(p)), t = p - i
  const list = TABLE[morning ? 'morning' : 'evening']
  if (height > 20) { // around noon both halves of the day meet
    const other = TABLE[morning ? 'evening' : 'morning'], w = smooth(20, 26, height) / 2
    return list[i].map((c, n) => blend(blend(c, list[i + 1][n], t), blend(other[i][n], other[i + 1][n], t), w))
  }
  return list[i].map((c, n) => blend(c, list[i + 1][n], t))
}

const WET = lab('#6f8791'), WET_NIGHT = lab('#101f28'), RAINY = [.62, .52, .42, .34, .26, .34, .3, .26, .2, .24, .06, .3]
/** The same colours under a covered or rainy sky: grey from above, and less contrast between the ridges. */
export function under(colors, wet, height) {
  if (wet <= 0) return colors
  const grey = blend(WET_NIGHT, WET, smooth(-9, 5, height))
  return colors.map((c, n) => blend(c, grey, RAINY[n] * wet))
}

export const css = c => `rgb(${rgb(c).join(' ')})`
const light = c => { const [r, g, b] = c.map(v => linear(v / 255)); return .2126 * r + .7152 * g + .0722 * b }
const ratio = (a, b) => (Math.max(a, b) + .05) / (Math.min(a, b) + .05)
const INK = [13, 43, 41], PAPER = [255, 255, 255]
export const VEIL = { dark: [10, 29, 42], light: PAPER } // the top of the sky turns to one of these behind the words
/** Which text reads better over some colours (RGB from 0 to 255), and how much veil it needs behind to reach 5 to 1.
    A dark veil looks like the evening and a white one over the night looks like a stain: that is why it counts three times. */
export function textOver(colors, was) {
  const sorted = colors.map(c => [light(c), c]).sort((a, b) => a[0] - b[0]), end = sorted.length - 1
  const need = (text, veil, [, c]) => { let much = 0; while (much < .9 && ratio(light(c.map((v, i) => mix(v, veil[i], much))), light(text)) < 5) much += .03; return much }
  const ink = need(INK, VEIL.light, sorted[Math.round(end * .015)]), paper = need(PAPER, VEIL.dark, sorted[Math.round(end * .985)]) // over the darkest and over the brightest
  const dark = was ? paper <= ink * 3 + .1 : paper < ink * 3 - .1 // it does not blink at the limit
  return { dark, veil: dark ? paper : ink }
}
