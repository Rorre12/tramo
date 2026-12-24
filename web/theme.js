// Before anything is painted: the theme and the language that were chosen, or the ones of the phone. It is small and waits for nobody.
{
  const root = document.documentElement, night = matchMedia('(prefers-color-scheme: dark)')
  const read = key => { try { return JSON.parse(localStorage.getItem('tramo.' + key)) } catch { return null } }
  const turn = () => {
    const chosen = read('theme')
    root.dataset.theme = (chosen === 'light' || chosen === 'dark' ? chosen : night.matches ? 'dark' : 'light')
    root.dispatchEvent(new Event('themed'))
  }
  const spoken = read('lang') ?? ((navigator.languages ?? [navigator.language]).some(tongue => /^es/i.test(tongue)) ? 'es' : 'en')
  if (spoken === 'en') root.lang = 'en'
  turn(); night.addEventListener('change', turn); addEventListener('storage', turn)
  root.addEventListener('retheme', turn)
}
