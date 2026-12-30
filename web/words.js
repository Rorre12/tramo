// The words of the page in two languages. Spanish is written in the code, and is the key of the English ones.

export const LANG = document.documentElement.lang.startsWith('en') ? 'en' : 'es'
export const english = LANG === 'en'
/** Only who reads in English downloads it. */
const { EN, HEARD } = english ? await import('./en.js') : { EN: {}, HEARD: [] }

/** t`Afecta ${n} viajes`: the sentence, or its translation with the same pieces. What has no translation stays in Spanish. */
export function t(parts, ...pieces) {
  if (!english) return parts.reduce((text, part, i) => text + pieces[i - 1] + part)
  const key = parts.reduce((text, part, i) => `${text}{${i - 1}}${part}`)
  if (!(key in EN)) console.warn('without English:', key)
  return (EN[key] ?? key).replace(/\{(\d)\}/g, (_, i) => pieces[i])
}
/** What the server says, always in Spanish and with few forms: where a notice is, the name of a way, a cause. */
export const heard = text => english && text ? HEARD.reduce((said, [form, words]) => said.replace(form, words), text) : text
/** What a notice says without the state it starts with, when the state is already written above it. */
export const rest = text => { const said = heard(text).replace(/^(?:Cierre total|Paso en un carril|Paso intermitente|Paso alternado|Paso parcial|Fully closed|One lane open|Stop-and-go traffic|Cars take turns|Partly open)(?:, | )(?=\S)/, ''); return said[0].toUpperCase() + said.slice(1) }
/** The words of an authority are never translated: the browser and the screen reader have to know in which language they are. */
export const VERBATIM = english ? { lang: 'es' } : {}
