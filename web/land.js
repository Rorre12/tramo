// The landscape, painted by the graphics card: sky, sun, moon, clouds, mist, four ridges and the plants in front.
// It only knows about pictures: scene.js tells it the heights, the colours and the weather of every column.
import { ROWS } from './sky.js'

export const COLUMNS = 512   // of heights
export const TINTS = 96      // of colour and weather
export const EXTRA = .15     // of the width, on each side, for when the camera moves
const LOOK = [32, 12]        // pixels of the tiny picture that tells what is behind the words

const VERTEX = `#version 300 es
uniform vec4 part; // which piece of the picture: all of it, or only what is behind the words
out vec2 at;
void main() { vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2); at = part.xy + vec2(p.x, 1. - p.y) * part.zw; gl_Position = vec4(p * 2. - 1., 0., 1.); }`

// Made once: soft noise (r, g), veins (b) and grain (a), all of them without seams.
const NOISE = `#version 300 es
precision highp float; precision highp int;
in vec2 at; out vec4 color;
float hash(ivec2 p, int n, uint seed) { p = ((p % n) + n) % n; uint h = uint(p.x) * 1597334673u ^ uint(p.y) * 3812015801u ^ seed * 2654435769u; h = (h ^ (h >> 15)) * 2246822519u; h = (h ^ (h >> 13)) * 3266489917u; return float(h ^ (h >> 16)) / 4294967295.; }
float value(vec2 p, int n, uint seed) { ivec2 i = ivec2(floor(p)); vec2 f = fract(p); f = f * f * f * (f * (f * 6. - 15.) + 10.);
  return mix(mix(hash(i, n, seed), hash(i + ivec2(1, 0), n, seed), f.x), mix(hash(i + ivec2(0, 1), n, seed), hash(i + ivec2(1, 1), n, seed), f.x), f.y); }
float fbm(vec2 p, int n, uint seed) { float s = 0., a = .5; for (int i = 0; i < 5; i++) { s += a * value(p * float(n), n, seed + uint(i)); n *= 2; a *= .5; } return s / .96875; }
float veins(vec2 p, int n, uint seed) { float s = 0., a = .5; for (int i = 0; i < 4; i++) { s += a * (1. - abs(2. * value(p * float(n), n, seed + uint(i)) - 1.)); n *= 2; a *= .5; } return s / .9375; }
void main() { color = vec4(fbm(at, 4, 1u), fbm(at, 5, 21u), veins(at, 6, 41u), hash(ivec2(gl_FragCoord.xy), 4096, 77u)); }`

const LAND = `#version 300 es
precision highp float;
uniform sampler2D land, tint, air, noise, plants;
uniform vec2 size;
uniform float px, time, span, sky, meadow, drift, slant, near;
uniform vec4 zoom, mid, push, base, tall;
uniform vec4 sun, moon;        // place, radius and how much is seen
uniform float high, age, lean; // height of the sun in degrees; age of the moon, from 0 to 1, and how much it is turned
uniform vec4 veil;             // the top of the sky, behind the words: colour and how much
uniform float under;           // where the words end
in vec2 at; out vec4 color;

// The seas of the moon, where they are: place and size, with the north above and the disc from -1 to 1
const vec4 SEAS[10] = vec4[10](vec4(-.23, -.54, .33, .28), vec4(.27, -.47, .2, .18), vec4(.5, -.15, .26, .2), vec4(.82, -.29, .09, .13), vec4(.76, .12, .14, .22),
  vec4(.54, .26, .1, .1), vec4(-.27, .34, .22, .18), vec4(-.57, .41, .12, .12), vec4(-.72, -.22, .22, .42), vec4(-.45, .02, .22, .18));

float column(float u) { return (u + ${EXTRA}) / ${(1 + 2 * EXTRA).toFixed(2)}; }
vec3 tone(float u, float row) { return texture(tint, vec2(column(u), (row + .5) / ${ROWS}.)).rgb; }
float hash(vec2 p) { p = fract(p * vec2(123.34, 456.21)); p += dot(p, p + 45.32); return fract(p.x * p.y); }

vec2 p;      // the pixel, in CSS pixels
float u;     // where on the trip it is
vec4 wx;     // cover, rain, mist, night
vec3 mist, glow; // glow: the light of the sun at its height
float toSun, low;  // low: 1 when it is near the horizon
float shade;       // how much veil there is at this height

/** One ridge over what is behind it. */
vec3 ridge(vec3 behind, float y, float slope, float row, float deep, float fog, float relief) {
  float d = p.y - y, inside = clamp(d * px + .5, 0., 1.);
  if (inside <= 0.) return behind;
  vec3 c = tone(u, row);
  float lit = clamp(slope * toSun * 1.6, -1., 1.) * exp(-max(d, 0.) / 16.);
  float spur = texture(noise, vec2((p.x + p.y * .7) / 420., (p.y - p.x * .22) / 420. + row * .13)).b - .55; // it does not follow the crest: it would look like a curtain
  c *= 1. + lit * .1 + spur * relief * 1.5 * smoothstep(0., 40., d);
  c = mix(c, glow, exp(-max(d, 0.) / 1.6) * sun.w * low * .6 * exp(-abs(p.x - sun.x) / (size.x * .22)));
  float bank = texture(noise, vec2((p.x + time * 1.5) / 760., p.y / 420. + row * .31)).r;
  c = mix(c, mist, clamp(smoothstep(0., deep, d) * fog * (.55 + bank * .9), 0., 1.));
  return mix(behind, mix(c, veil.rgb, shade), inside);
}

void main() {
  p = at * size;
  vec4 us = (p.x + push - size.x * .5) / size.x / zoom + mid;
  u = us.x;
  wx = texture(air, vec2(column(u), .5));
  mist = tone(u, 11.);
  toSun = clamp((sun.x - p.x) / 90., -1., 1.) * (.35 + .65 * sun.w);
  float noon = smoothstep(4., 26., high), red = smoothstep(8., -1., high);
  low = 1. - .8 * noon; glow = mix(mix(vec3(1., .83, .5), vec3(1., .95, .78), noon), vec3(1., .57, .27), red);

  float v = clamp(p.y / sky, 0., 1.);
  vec3 c = tone(u, v < .45 ? v / .45 : v < .68 ? 1. + (v - .45) / .23 : v < .84 ? 2. + (v - .68) / .16 : 3. + (v - .84) / .16);
  shade = veil.a * (1. - smoothstep(-8., 130., p.y - under));
  c = mix(c, veil.rgb, shade);

  // Clouds: light above and flat below; with rain they become a single ceiling. They go over the sun and the moon,
  // which are only seen where the clouds are thin. Through a closed sky there is no disc, only some light.
  float cloud = 0., clear = 1., toMoon = length(p - moon.xy); vec3 wool = c;
  if (wx.r > .01) {
    vec2 s = vec2(p.x + time * drift, p.y * 1.9);
    float a = texture(noise, s / 1900.).r, b = texture(noise, s / 820. + .37).g, up = texture(noise, (s - vec2(0., 44.)) / 820. + .37).g;
    float shape = a * .6 + b * .4, base = 1. - smoothstep(.62 + .3 * wx.g, 1.02 + .2 * wx.g, v);
    cloud = smoothstep(0., .3, shape * (.4 + .6 * base) - (.68 - .52 * wx.r - .12 * wx.g)) * (.42 + .4 * wx.r);
    vec3 light = mix(tone(u, 3.4), vec3(1.), .55 * (1. - wx.a)), dark = mix(tone(u, 1.2), vec3(.4, .49, .54) * (1. - .75 * wx.a), .3 + .45 * wx.g);
    wool = mix(dark, light, clamp(.52 + (b - up) * 2.2 - wx.g * .28, 0., 1.));
    wool = mix(wool, glow, exp(-length(p - sun.xy) / 95.) * sun.w * .6 * (1. - .7 * wx.g)) + vec3(.3, .39, .43) * exp(-toMoon / 85.) * moon.w * .55 * (1. - .6 * wx.g);
    clear = pow(1. - cloud, 3.) * smoothstep(.95, .62, wx.r);
  }
  vec2 m = (p - moon.xy) / moon.z;
  float inMoon = moon.w * clamp((1. - length(m)) * moon.z * px * .8 + .5, 0., 1.);
  if (wx.a > .01) { // stars, fewer near the horizon and under the clouds
    vec2 g = p / 31., cell = floor(g);
    float r = hash(cell);
    if (r > .66) {
      vec2 o = vec2(hash(cell + 3.1), hash(cell + 8.7)) * .8 + .1;
      float d = length(fract(g) - o) * 31., big = .55 + (r - .66) * 2.6;
      c += vec3(.92, .96, 1.) * wx.a * (1. - inMoon) * (1. - wx.r * .95) * smoothstep(big + .5, big - .5, d) * (.62 + .38 * sin(time * (.5 + r) + r * 60.)) * (1. - v * v * .8);
    }
  }
  if (sun.w > .003) { // white and gold when it is high, orange when it sets
    float d = length(p - sun.xy), out_ = max(d - sun.z, 0.);
    float open_ = .42 * exp(-out_ / (sun.z * .7)) + .34 * exp(-out_ / (sun.z * 2.8)) + .24 * low * exp(-out_ / (size.x * .16 + 70.)), shut = .2 * exp(-d * d / (sun.z * sun.z * 16.)); // behind the clouds, a light without edges
    c = mix(c, glow, mix(shut, open_, clear) * sun.w);
    vec3 core = mix(mix(vec3(1., .92, .62), vec3(1., .95, .66), noon), vec3(1., .72, .37), red), rim = mix(mix(vec3(1., .79, .34), vec3(1., .85, .4), noon), vec3(1., .5, .2), red);
    c = mix(c, mix(core, rim, smoothstep(.1, 1., d / sun.z)), clamp((sun.z - d) * px * .8 + .5, 0., 1.) * sun.w * clear);
  }
  if (moon.w > .003) {
    float far = max(toMoon - moon.z, 0.);
    c += vec3(.5, .63, .68) * mix(.09 * exp(-toMoon * toMoon / 3600.), (exp(-far / 16.) * .16 + exp(-far / 70.) * .13) * (1. - inMoon), clear) * moon.w;
    if (inMoon > 0.) {
      m = mat2(cos(lean), -sin(lean), sin(lean), cos(lean)) * m;
      float dry = 1., k = cos(6.28318 * age) * sqrt(max(0., 1. - m.y * m.y)), lit = smoothstep(-.07, .07, age < .5 ? m.x - k : -m.x - k);
      for (int i = 0; i < 10; i++) dry = min(dry, smoothstep(.5, 1.25, length((m - SEAS[i].xy) / SEAS[i].zw)));
      vec3 face = mix(vec3(.79, .8, .77), vec3(1., .98, .9), dry) * (1. - .1 * dot(m, m));
      c = mix(c, mix(c + vec3(.05, .07, .08), face, lit), inMoon * clear);
    }
  }
  c = mix(c, mix(wool, veil.rgb, shade), cloud);
  c += (texture(noise, gl_FragCoord.xy / 256.).a - .5) * .026;

  vec4 h, e; // heights and slopes of the four ridges, each with its own camera
  float step = 9. / ${COLUMNS}.; // the light looks at the shape, not at every stone
  vec2 q0 = vec2(column(us.x), .5), q1 = vec2(column(us.y), .5), q2 = vec2(column(us.z), .5), q3 = vec2(column(us.w), .5), o = vec2(step, 0.);
  h = vec4(texture(land, q0).r, texture(land, q1).g, texture(land, q2).b, texture(land, q3).a);
  e = vec4(texture(land, q0 + o).r - texture(land, q0 - o).r, texture(land, q1 + o).g - texture(land, q1 - o).g, texture(land, q2 + o).b - texture(land, q2 - o).b, texture(land, q3 + o).a - texture(land, q3 - o).a);
  vec4 y = base - h * tall, slope = -e * tall / (2. * step * ${(1 + 2 * EXTRA).toFixed(2)} * size.x * zoom);

  float wet = wx.g, damp = .42 + .5 * wx.b;
  c = ridge(c, y.w, slope.w, 5., span * .5, damp * 1.05, .05);
  c = ridge(c, y.z, slope.z, 6., span * .52, damp * .95, .07);
  if (wet > .004) { // the curtain of rain, between the ridges
    float fall = texture(noise, vec2((p.x - p.y * slant) / 120., p.y / 900. - time * .55)).r;
    c = mix(c, mix(mist, tone(u, 1.), .35), clamp(wet * 1.1, 0., 1.) * smoothstep(sky * .55, sky * 1.05, p.y) * (.38 + .5 * fall));
  }
  c = ridge(c, y.y, slope.y, 7., span * .55, damp * .85, .09);

  float d = p.y - y.x, inside = clamp(d * px + .5, 0., 1.);
  if (inside > 0.) { // the mountain of the trip
    vec3 m = mix(tone(u, 8.), tone(u, 9.), smoothstep(0., span * .62, d));
    float lit = clamp(slope.x * toSun * 1.5, -1., 1.) * exp(-max(d, 0.) / 20.);
    vec2 q = vec2(p.x + push.x + mid.x * zoom.x * size.x, p.y);
    float spur = texture(noise, vec2(q.x + q.y * .8, q.y - q.x * .26) / 360.).b - .55, soft = texture(noise, vec2(q.x / 620., q.y / 420.)).r - .5;
    m *= 1. + lit * .16 + spur * .2 * smoothstep(0., 60., d) + soft * .14;
    m = mix(m, glow, exp(-max(d, 0.) / 2.) * sun.w * low * .32 * exp(-abs(p.x - sun.x) / (size.x * .2)));
    m = mix(m, mist, smoothstep(span * .2, span * .95, d) * damp * .16);
    c = mix(c, m, inside);
  }
  if (wet > .004) c = mix(c, mist, wet * .13 * smoothstep(sky * .5, base.x, p.y));

  // The plants: pines above, ceibas and palms below, as in Chiapas.
  float run = mid.x * zoom.x * size.x * near, x = p.x + push.x * near + run - size.x * .5, big = 40. * near;
  float low = meadow + (5. * sin(x / 83.) + 3. * sin(x / 37. + 2.)) * near, deep = p.y - low;
  if (deep > -big) {
    float wide = 64. * near, cell = floor(x / wide), home = ((cell + .5) * wide - run) / (size.x * zoom.x * near) + mid.x;
    float high = texture(land, vec2(column(home), .5)).r * 3000. + (hash(vec2(cell, 3.)) - .5) * 500.;
    float a = max(clamp((deep + 1.) * px + .5, 0., 1.), textureLod(plants, vec2(x / 1024. / near, (clamp((deep + big) / big, .06, .99) + (high > 1250. ? 0. : 1.)) / 2.), 0.).a);
    c = mix(c, tone(u, 10.), a);
  }
  color = vec4(c, 1.);
}`

/** Silhouettes of plants, drawn once: a row of pines and a row of the ones that grow in the lowlands.
    Nothing leaves its cell of 128, because the next one may belong to the other row. */
function plants() {
  const canvas = Object.assign(document.createElement('canvas'), { width: 2048, height: 160 }), pen = canvas.getContext('2d')
  let seed = 7
  const any = (a, b) => { seed = (seed * 16807) % 2147483647; return a + (b - a) * seed / 2147483647 }
  pen.fillStyle = pen.strokeStyle = '#000'; pen.lineCap = 'round'
  const bush = (left, y, r) => { pen.beginPath(); pen.ellipse(left + any(r * 1.2 + 1, 127 - r * 1.2), y + r * any(0, .4), r * 1.2, r, 0, 0, 7); pen.fill() }
  const row = (from, paint) => { pen.save(); pen.beginPath(); pen.rect(0, from + 4, 2048, 76); pen.clip(); paint(); pen.restore() } // one row never touches the other
  row(0, () => { for (let cell = 0; cell < 16; cell++) {
    const left = cell * 128
    for (let k = 0; k < 3; k++) { // pines
      const x = left + any(20, 108), h = any(34, 72), w = h * any(.26, .36), y = 80
      pen.fillRect(x - 1.5, y - h * .2, 3, h * .2)
      for (let t = 0; t < 4; t++) { const top = y - h + t * h * .19, wide = w * (.4 + t * .22); pen.beginPath(); pen.moveTo(x, top); pen.lineTo(x + wide / 1.6, top + h * .32); pen.lineTo(x - wide / 1.6, top + h * .32); pen.fill() }
    }
    for (let b = 0; b < 5; b++) bush(left, 80, any(5, 10))
  } })
  row(80, () => { for (let cell = 0; cell < 16; cell++) {
    const left = cell * 128, x = left + any(36, 92), y = 160, kind = cell % 4
    if (kind === 1) { // a palm
      const h = any(48, 66), lean = any(-9, 9)
      pen.lineWidth = 3; pen.beginPath(); pen.moveTo(x, y); pen.quadraticCurveTo(x + lean * .2, y - h * .6, x + lean, y - h); pen.stroke()
      for (let f = 0; f < 8; f++) { const a = Math.PI * (1.02 + f / 7 * .96), r = any(17, 24); pen.lineWidth = 3.4; pen.beginPath(); pen.moveTo(x + lean, y - h); pen.quadraticCurveTo(x + lean + Math.cos(a) * r * .7, y - h + Math.sin(a) * r * .8, x + lean + Math.cos(a) * r, y - h + Math.sin(a) * r * .35 + 5); pen.stroke() }
    } else if (kind === 3) { // a ceiba: a straight trunk and a wide crown
      const h = any(56, 72)
      pen.beginPath(); pen.moveTo(x - 6, y); pen.lineTo(x - 2, y - h * .5); pen.lineTo(x + 2, y - h * .5); pen.lineTo(x + 6, y); pen.fill()
      pen.lineWidth = 2.4; for (const s of [-1, 1]) { pen.beginPath(); pen.moveTo(x, y - h * .45); pen.lineTo(x + s * 17, y - h * .74); pen.stroke() }
      for (let b = 0; b < 9; b++) { pen.beginPath(); pen.ellipse(x + (b - 4) * 6.4, y - h * .8 - Math.sin(b / 8 * Math.PI) * h * .13, 9, 6.5, 0, 0, 7); pen.fill() }
    }
    for (let b = 0; b < 7; b++) bush(left, y, any(8, 17))
  } })
  return canvas
}

/** Returns null if this browser has no WebGL2: scene.js then paints a simpler landscape. */
export function createLand(canvas, onlost) {
  const gl = canvas.getContext('webgl2', { antialias: false, alpha: false, powerPreference: 'low-power' })
  if (!gl) return null
  const build = fragment => {
    const program = gl.createProgram()
    for (const [type, source] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, fragment]]) {
      const shader = gl.createShader(type)
      gl.shaderSource(shader, source); gl.compileShader(shader); gl.attachShader(program, shader)
    }
    gl.linkProgram(program)
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program) + gl.getAttachedShaders(program).map(s => gl.getShaderInfoLog(s)).join('\n'))
    return program
  }
  const texture = (unit, wrap, filter = gl.LINEAR) => {
    const t = gl.createTexture()
    gl.activeTexture(gl.TEXTURE0 + unit); gl.bindTexture(gl.TEXTURE_2D, t)
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, wrap); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, wrap)
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, filter); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR)
    return t
  }
  let program, where = {}, small, asked = null, pack = null
  const pixels = new Uint8Array(LOOK[0] * LOOK[1] * 4)
  function setup() {
    gl.bindVertexArray(gl.createVertexArray())
    texture(0, gl.CLAMP_TO_EDGE); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA16F, COLUMNS, 1, 0, gl.RGBA, gl.FLOAT, null)
    texture(1, gl.CLAMP_TO_EDGE); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, TINTS, ROWS, 0, gl.RGBA, gl.UNSIGNED_BYTE, null)
    texture(2, gl.CLAMP_TO_EDGE); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA16F, TINTS, 1, 0, gl.RGBA, gl.FLOAT, null)
    const noise = texture(3, gl.REPEAT, gl.LINEAR_MIPMAP_LINEAR)
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, 512, 512, 0, gl.RGBA, gl.UNSIGNED_BYTE, null)
    const frame = gl.createFramebuffer()
    gl.bindFramebuffer(gl.FRAMEBUFFER, frame); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, noise, 0)
    const noisy = build(NOISE)
    gl.useProgram(noisy); gl.uniform4f(gl.getUniformLocation(noisy, 'part'), 0, 0, 1, 1); gl.viewport(0, 0, 512, 512); gl.drawArrays(gl.TRIANGLES, 0, 3)
    gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.deleteFramebuffer(frame)
    gl.generateMipmap(gl.TEXTURE_2D)
    texture(4, gl.REPEAT, gl.LINEAR_MIPMAP_LINEAR)
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, plants()); gl.generateMipmap(gl.TEXTURE_2D)
    program = build(LAND); gl.useProgram(program)
    where = {}
    for (let i = 0; i < gl.getProgramParameter(program, gl.ACTIVE_UNIFORMS); i++) { const { name } = gl.getActiveUniform(program, i); where[name] = gl.getUniformLocation(program, name) }
    ;['land', 'tint', 'air', 'noise', 'plants'].forEach((name, i) => gl.uniform1i(where[name], i))
    const colour = gl.createRenderbuffer()
    gl.bindRenderbuffer(gl.RENDERBUFFER, colour); gl.renderbufferStorage(gl.RENDERBUFFER, gl.RGBA8, ...LOOK)
    small = gl.createFramebuffer(); gl.bindFramebuffer(gl.FRAMEBUFFER, small); gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.RENDERBUFFER, colour); gl.bindFramebuffer(gl.FRAMEBUFFER, null)
    asked = null
  }
  setup()
  canvas.addEventListener('webglcontextlost', e => { e.preventDefault(); onlost(true) })
  canvas.addEventListener('webglcontextrestored', () => { setup(); onlost(false) })
  const fill = (unit, width, height, type, data) => { gl.activeTexture(gl.TEXTURE0 + unit); gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, width, height, gl.RGBA, type, data) }
  function send(values) {
    for (const [name, v] of Object.entries(values)) {
      const at = where[name]
      if (at == null) continue
      if (typeof v === 'number') gl.uniform1f(at, v)
      else if (v.length === 2) gl.uniform2fv(at, v); else if (v.length === 3) gl.uniform3fv(at, v); else gl.uniform4fv(at, v)
    }
    gl.drawArrays(gl.TRIANGLES, 0, 3)
  }
  return {
    heights: data => fill(0, COLUMNS, 1, gl.FLOAT, data),
    colours: data => fill(1, TINTS, ROWS, gl.UNSIGNED_BYTE, data),
    weather: data => fill(2, TINTS, 1, gl.FLOAT, data),
    /** values: {name: number or list}, every uniform of the program. */
    draw(values) {
      gl.viewport(0, 0, canvas.width, canvas.height)
      send({ ...values, part: [0, 0, 1, 1] })
    },
    /** Paints what is behind some words, without the veil, in a tiny picture. Nothing waits for it: the answer is in seen() some frames later. */
    look(values, [left, top, right, bottom]) {
      if (asked) return false
      const [w, h] = values.size
      gl.bindFramebuffer(gl.FRAMEBUFFER, small); gl.viewport(0, 0, ...LOOK)
      send({ ...values, veil: [0, 0, 0, 0], part: [left / w, top / h, (right - left) / w, (bottom - top) / h] })
      pack = gl.createBuffer()
      gl.bindBuffer(gl.PIXEL_PACK_BUFFER, pack); gl.bufferData(gl.PIXEL_PACK_BUFFER, pixels.length, gl.STREAM_READ)
      gl.readPixels(0, 0, ...LOOK, gl.RGBA, gl.UNSIGNED_BYTE, 0); gl.bindBuffer(gl.PIXEL_PACK_BUFFER, null)
      gl.bindFramebuffer(gl.FRAMEBUFFER, null)
      asked = gl.fenceSync(gl.SYNC_GPU_COMMANDS_COMPLETE, 0); gl.flush()
      return true
    },
    seen() {
      if (!asked || gl.clientWaitSync(asked, 0, 0) === gl.TIMEOUT_EXPIRED) return null
      gl.deleteSync(asked); asked = null
      gl.bindBuffer(gl.PIXEL_PACK_BUFFER, pack); gl.getBufferSubData(gl.PIXEL_PACK_BUFFER, 0, pixels); gl.bindBuffer(gl.PIXEL_PACK_BUFFER, null); gl.deleteBuffer(pack)
      return Array.from({ length: LOOK[0] * LOOK[1] }, (_, i) => [pixels[i * 4], pixels[i * 4 + 1], pixels[i * 4 + 2]])
    },
    get looking() { return asked !== null },
  }
}
