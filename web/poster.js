// A letter-size poster for a bus station or a shop. It says nothing about today, because it stays on the wall for months.
import { api, el, put, shape, startName } from './common.js'
import { qr, squares } from './qr.js'
import { addressOf, isLocal } from './share.js'

const $ = id => document.getElementById(id), wanted = location.hash.slice(1)
$('print').addEventListener('click', () => print())
try {
  const [board, trip] = await Promise.all([api('/board'), api('/trips/' + (wanted || 'pichucalco'))]), link = addressOf(board, trip), way = trip.ways[0]
  const grid = qr(link), n = grid.length, code = shape('svg', { viewBox: `-3 -3 ${n + 6} ${n + 6}`, role: 'img', 'aria-label': `Código para abrir ${link}`, 'shape-rendering': 'crispEdges' }, shape('path', { d: squares(grid), fill: '#10302f' }))
  const top = Math.max(...way.relief.map(r => r[1]), 1200), line = k => way.relief.map(([, z], i, all) => `${(i / (all.length - 1) * 800).toFixed(1)} ${(190 - z / top * 150 * k).toFixed(1)}`).join('L')
  const hills = shape('svg', { viewBox: '0 0 800 200', 'aria-hidden': 'true', class: 'hills', preserveAspectRatio: 'none' }, shape('path', { d: `M0 200L${line(1)}L800 200Z`, fill: '#0f4f42' }), shape('path', { d: `M${line(1)}`, fill: 'none', stroke: '#ffb429', 'stroke-width': 5, 'stroke-linejoin': 'round' }))
  document.title = `Cartel de ${startName(trip)} a ${trip.name} | Tramo`
  put($('paper'), el('div', { class: 'sky' }, el('p', { class: 'from' }, `De ${startName(trip)} a`), el('h1', { class: trip.name.length > 16 ? 'long' : '' }, trip.name), el('p', { class: 'ask' }, 'Míralo antes de salir'), hills),
    el('div', { class: 'code' }, code, el('div', {}, el('h2', {}, 'Apunta tu cámara aquí'), el('ul', {}, ...['Avisos del camino, con su fuente', 'Lluvia a la hora en que pasas', 'Otros caminos, si hay un cierre'].map(text => el('li', {}, text))), el('p', { class: 'link' }, link.replace(/^https?:\/\//, '')))),
    el('p', { class: 'foot' }, 'Tramo es gratis y no es un sitio oficial. Antes de salir, confirma con Protección Civil.'))
  if (isLocal(link)) put($('hint'), 'Ojo: este código solo abre en esta computadora o en su wifi. Imprímelo cuando Tramo tenga su dirección pública.')
} catch { put($('paper'), el('p', { class: 'foot' }, 'No pudimos hacer el cartel. Revisa tu conexión y el nombre del destino.')) }
