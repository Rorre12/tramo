// A few herons that cross the valley when the sun is low, as they do in the lowlands of Chiapas on their way to sleep.
// They have no data behind, so they never hide any: one flight, a long rest, and none at night, in the rain, when nobody has touched the page for a minute
// or for who asked for less movement.
// The browser moves them without painting the mountains again.
import { calm } from './motion.js'

const SHAPE = 'http://www.w3.org/2000/svg', ACROSS = 30000, REST = 40000

export function createHerons({ box, scene, seen }) {
  const flock = document.createElement('div')
  flock.className = 'herons'; flock.hidden = true; flock.setAttribute('aria-hidden', 'true')
  const wings = Array.from({ length: 7 }, (_, i) => {
    const row = Math.ceil(i / 2), side = i % 2 ? 1 : -1, bird = document.createElementNS(SHAPE, 'svg'), line = document.createElementNS(SHAPE, 'path')
    bird.setAttribute('viewBox', '-9 -7 18 14'); line.setAttribute('d', 'M-8-3.4Q-3.6-4.4 0 0Q3.6-4.4 8-3.4')
    bird.style.left = `${96 - row * 16 - (i % 3) * 3}px`; bird.style.top = `${30 + side * row * 7}px`; bird.style.scale = 1 - row * .07
    bird.append(line); flock.append(bird)
    return line
  })
  box.append(flock)
  let timer = 0, flying = []
  const land = () => { for (const flight of flying) flight.cancel(); flying = []; flock.hidden = true }
  function plan(wait) { clearTimeout(timer); timer = setTimeout(fly, wait) }
  function fly() {
    const { W } = scene.size, height = scene.sun?.e
    if (calm.matches || flying.length || document.hidden || scene.asleep || !seen() || scene.wettest > .4 || !(height > -4 && height < 15)) return plan(6000)
    const y = Math.max(40, scene.skyline - 62)
    flock.hidden = false
    const across = flock.animate([{ transform: `translate(-130px, ${y + 26}px)` }, { transform: `translate(${W * .45}px, ${y - 4}px)`, offset: .5 }, { transform: `translate(${W + 30}px, ${y - 22}px)` }], { duration: ACROSS * Math.max(1, Math.min(1.7, W / 640)), easing: 'linear' })
    flying = [across, ...wings.map((wing, i) => wing.animate([{ transform: 'scaleY(1)' }, { transform: 'scaleY(-.55)' }], { duration: 430 + i * 17, delay: -i * 140, direction: 'alternate', iterations: Infinity, easing: 'ease-in-out' }))]
    across.onfinish = () => { land(); plan(REST) }
  }
  plan(3500)
  return {
    /** The trip or the hour changed: the ones in flight leave if it is not their moment any more. */
    look() { if (flying.length && (!seen() || scene.wettest > .4 || !(scene.sun.e > -6 && scene.sun.e < 18))) land(); if (!flying.length) plan(3500) },
  }
}
