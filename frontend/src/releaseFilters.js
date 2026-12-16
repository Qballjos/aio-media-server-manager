/** "Search all": the choices and the filtering done in the browser over what Prowlarr returned. */
export const CATEGORIES = [
  ['', 'All'],
  ['movies', 'Films'],
  ['series', 'Series'],
  ['music', 'Music'],
  ['books', 'Books'],
  ['games', 'Games'],
  ['software', 'Software'],
  ['other', 'Other'],
]
export const RESOLUTIONS = ['2160p', '1080p', '720p']
export const MIN_SEEDERS = [1, 10, 50]
const GB = 1024 ** 3
export const SIZES = [
  { value: 'small', label: '< 1 GB', min: 0, max: GB },
  { value: 'medium', label: '1–10 GB', min: GB, max: 10 * GB },
  { value: 'large', label: '10–50 GB', min: 10 * GB, max: 50 * GB },
  { value: 'huge', label: '> 50 GB', min: 50 * GB, max: Infinity },
]
export const AGES = [
  { value: 1, label: 'Past day' },
  { value: 7, label: 'Past week' },
  { value: 30, label: 'Past month' },
  { value: 365, label: 'Past year' },
]
export const SORTS = [
  { value: 'seeders', label: 'Most seeders' },
  { value: 'newest', label: 'Newest' },
  { value: 'largest', label: 'Largest' },
]

export const emptyFilters = () => ({ resolution: '', indexer: '', seeders: 0, size: '', age: 0, protocol: '' })

export function resolutionOf(title) {
  const text = String(title || '')
  if (/(^|[^a-z0-9])(2160p|4k|uhd)($|[^a-z0-9])/i.test(text)) return '2160p'
  return /(^|[^a-z0-9])(1080p|720p)($|[^a-z0-9])/i.exec(text)?.[2].toLowerCase() || ''
}

const known = (value) => typeof value === 'number'
const order = {
  seeders: (row) => (known(row.seeders) && row.protocol === 'torrent' ? row.seeders : -1),
  newest: (row) => (known(row.age) ? -row.age : -Infinity),
  largest: (row) => (known(row.size) ? row.size : -1),
}

export function filterReleases(rows, filters, sort = 'seeders') {
  const size = SIZES.find((one) => one.value === filters.size)
  const by = order[sort] || order.seeders
  return rows
    .filter(
      (row) =>
        (!filters.resolution || resolutionOf(row.title) === filters.resolution) &&
        (!filters.indexer || row.indexer === filters.indexer) &&
        // Usenet has no seeders, so the minimum only speaks about torrents.
        (!filters.seeders || row.protocol !== 'torrent' || (row.seeders ?? -1) >= filters.seeders) &&
        (!size || (known(row.size) && row.size >= size.min && row.size < size.max)) &&
        (!filters.age || (known(row.age) && row.age <= filters.age)) &&
        (!filters.protocol || row.protocol === filters.protocol),
    )
    .sort((a, b) => by(b) - by(a) || 0)
}
