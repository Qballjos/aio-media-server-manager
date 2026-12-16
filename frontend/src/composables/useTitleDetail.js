import { computed, ref } from 'vue'
import { apiError, apiRequest, readJson } from '../api.js'
import { t } from '../i18n/index.js'

/** What Seerr knows about the title on the card. A slow reply for an earlier title is dropped. */
export function useTitleDetail() {
  const item = ref(null)
  const detail = ref(null)
  const loading = ref(false)
  const error = ref('')
  const logo = ref('')
  let version = 0

  /** The logo is extra: it may come late or not at all, and the card does not wait for it. */
  async function loadLogo(url, current) {
    try {
      const res = await apiRequest(url)
      const data = await readJson(res)
      if (res.ok && current === version) logo.value = data.logo || ''
    } catch (_) {
      /* the title stays in letters */
    }
  }

  async function load(media, url, logoUrl = '') {
    const current = ++version
    item.value = media
    detail.value = null
    error.value = ''
    logo.value = ''
    loading.value = !!url
    if (logoUrl) loadLogo(logoUrl, current)
    if (!url) return
    try {
      const res = await apiRequest(url, { signal: AbortSignal.timeout(12000) })
      const data = await readJson(res)
      if (current !== version) return
      if (res.ok) detail.value = data
      else error.value = apiError(data, t('Could not load this title from Seerr.'))
    } catch (_) {
      if (current === version) error.value = t('Could not load this title from Seerr.')
    } finally {
      if (current === version) loading.value = false
    }
  }

  function clear() {
    version += 1
    item.value = null
    detail.value = null
    logo.value = ''
  }

  const title = computed(() => detail.value?.title || item.value?.title || '')
  const series = computed(() => item.value?.mediaType === 'tv')
  /** The line under the title: years, length and where the title stands. */
  const facts = computed(() => {
    const data = detail.value || {}
    const year = data.year || item.value?.year?.slice(0, 4) || ''
    const out = []
    if (year) out.push(series.value && data.endYear > year ? `${year}–${data.endYear}` : year)
    if (series.value) {
      const count = data.seasons?.filter((season) => season.number > 0).length
      if (count) out.push(t(count === 1 ? '{n} season' : '{n} seasons', { n: count }))
      if (data.continuing) out.push(t('Still airing'))
    } else if (data.runtime) {
      const h = Math.floor(data.runtime / 60)
      const m = data.runtime % 60
      out.push(h ? t('{h} h {m} min', { h, m }) : t('{m} min', { m }))
    }
    const media = item.value || {}
    if (media.available || data.status === 'available') out.push(t('Available'))
    else if (media.partiallyAvailable || media.availableSeasons?.length || data.status === 'partial') {
      out.push(t('Partially available'))
    } else if (data.status === 'requested' || media.status === 'requested') out.push(t('Requested'))
    return out
  })

  return { item, detail, logo, loading, error, title, series, facts, load, clear }
}
