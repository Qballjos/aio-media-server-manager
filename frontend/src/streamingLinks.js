// TMDB provider id → the service itself. It gives no per-title link, so search where the service supports it.
const q = encodeURIComponent
const prime = (title) => `https://www.primevideo.com/search/?phrase=${q(title)}`
const LINKS = {
  8: (title) => `https://www.netflix.com/search?q=${q(title)}`,
  9: prime,
  119: prime,
  350: (title) => `https://tv.apple.com/search?term=${q(title)}`,
  337: () => 'https://www.disneyplus.com/',
  1899: () => 'https://play.max.com/',
  72: () => 'https://www.videoland.com/',
  472: () => 'https://app.nlziet.nl/',
  1773: () => 'https://www.skyshowtime.com/',
}

export function streamingUrl(id, title = '') {
  return LINKS[id]?.(title) || ''
}
