import { computed, nextTick, ref, watch } from 'vue'
import { apiError, apiRequest as defaultApiRequest, readJson as defaultReadJson } from '../api.js'
import { t } from '../i18n/index.js'

function isHiddenTrendingStatus(item) {
  return ['available', 'partial', 'requested', 'monitored', 'deleted'].includes(String(item?.status || ''))
}

// The server sends English detail text; numbers beside it let us translate the line.
// The tile shows the compact form ("S02E05", "S02E03–E07"); `full` gives the long form for its title.
function recentDetail(item, full = false) {
  if (item.seasonCount) return t('{count} seasons', { count: item.seasonCount })
  if (item.seasonNumber == null) return item.detail || ''
  const number = String(item.seasonNumber).padStart(2, '0')
  if (item.episodeFrom != null && !full) {
    const episode = (value) => `E${String(value).padStart(2, '0')}`
    const range =
      item.episodeTo > item.episodeFrom
        ? `${episode(item.episodeFrom)}–${episode(item.episodeTo)}`
        : episode(item.episodeFrom)
    return `S${number}${range}`
  }
  if (item.episodeFrom != null && item.episodeFrom === item.episodeTo) return item.detail || ''
  const season =
    item.seasonNumber === 0 ? t('Specials') : t(full ? 'Season {number}' : 'S{number}', { number })
  if (!item.episodeCount) return season
  return `${season} · ${t(full ? '{count} episodes' : '{count} ep.', { count: item.episodeCount })}`
}

/** Trending and Recently added rails for Home: shared filter, paging, and the title and trailer dialogs. */
export function useHomeRails({
  snapshot,
  withPublicUrls,
  mediaTypeMatches,
  apiRequest = defaultApiRequest,
  readJson = defaultReadJson,
}) {
  const trendingFilter = ref('all')
  const trendingFilterBusy = ref(false)
  const trendingFilterError = ref('')

  async function loadTrendingFilter() {
    try {
      const response = await apiRequest('/api/media-discovery/trending-filter')
      if (!response.ok) return
      const data = await readJson(response)
      if (!trendingFilterBusy.value && ['all', 'movie', 'tv'].includes(data.filter))
        trendingFilter.value = data.filter
    } catch (_) {
      // Keep the current filter when the saved one cannot be loaded.
    }
  }

  async function setTrendingFilter(filter) {
    if (filter === trendingFilter.value || trendingFilterBusy.value) return
    trendingFilterBusy.value = true
    trendingFilterError.value = ''
    try {
      const response = await apiRequest('/api/media-discovery/trending-filter', {
        method: 'PUT',
        body: JSON.stringify({ filter }),
      })
      if (!response.ok) throw new Error()
      trendingFilter.value = filter
    } catch (_) {
      trendingFilterError.value = t('Could not save the shared Trending filter.')
    } finally {
      trendingFilterBusy.value = false
    }
  }

  // Every Jellyfin show and movie, newest first, appended as the rail scrolls; the snapshot keeps the latest activity fresh.
  const recentMore = ref([])
  const recentItems = computed(() => {
    const seen = new Set()
    return [...(snapshot.value.recent || []), ...recentMore.value]
      .filter((item) => {
        const key = `${item.source}-${item.id || item.title}`
        if (seen.has(key)) return false
        seen.add(key)
        return true
      })
      .map((item) => withPublicUrls(item, item.source))
  })

  // Pages 2+ of Seerr's trending list, appended as the rail scrolls; the snapshot keeps page 1 fresh.
  const trendingMore = ref([])
  // Films and series together: the trending looks have no filter control, so the shared filter must not reach them.
  const allTrendingItems = computed(() => {
    const seen = new Set()
    return [...(snapshot.value.trending || []), ...trendingMore.value]
      .filter((item) => {
        const key = `${item.mediaType}-${item.mediaId}`
        if (seen.has(key)) return false
        seen.add(key)
        return !isHiddenTrendingStatus(item)
      })
      .map((item) => withPublicUrls(item, 'seerr'))
  })
  const trendingItems = computed(() =>
    allTrendingItems.value.filter((item) => mediaTypeMatches(item, trendingFilter.value)),
  )

  const recentRail = ref(null)
  const trendingRail = ref(null)

  // Seerr's trending and Jellyfin's titles come up to 500 pages at a time; fetch the next once the rail
  // is within a screen of its end. `shown` is the page the snapshot already covers.
  function railPager(railRef, more, path, shown) {
    let page = shown
    let done = false
    let loading = false
    // A filter that matches nothing on the pages so far hides the rail; fetch a few pages blind to find matches.
    let blindPages = 0
    // `force` (a look asking for more) skips the rail's scroll check; the shared loading and end guards still apply.
    async function load(force = false) {
      const rail = railRef.value
      if (loading || done) return
      if (force) {
        // Fetched for a look, not for the rail.
      } else if (rail) {
        blindPages = 0
        if (rail.scrollWidth - rail.scrollLeft - rail.clientWidth > rail.clientWidth) return
      } else if (++blindPages > 5) {
        return
      }
      loading = true
      let loaded = false
      try {
        const res = await apiRequest(`${path}?page=${page + 1}`)
        const data = res.ok ? await readJson(res) : null
        if (data && !data.error) {
          page += 1
          more.value = [...more.value, ...(data.items || [])]
          done = !(data.items || []).length || page >= 500
          loaded = true
        }
      } catch {
        // A failed page is tried again on the next scroll.
      } finally {
        loading = false
      }
      // A filtered rail, or a page of titles the rail already shows, can still end inside the screen; keep going.
      // A look asking for more is asked again by its own component when the new rows arrive.
      if (loaded && !force) nextTick(load)
    }
    return load
  }
  const trendingPager = railPager(trendingRail, trendingMore, '/api/homepage/trending', 1)
  // Rails ask for a page as they scroll; the trending looks ask directly and share the same pages.
  const loadMoreTrending = () => trendingPager(false)
  const loadMoreTrendingLook = () => trendingPager(true)
  // Jellyfin's title pages start over from the newest, so the snapshot's tiles come again and are skipped.
  const recentPager = railPager(recentRail, recentMore, '/api/homepage/recent', 0)
  const loadMoreRecent = () => recentPager(false)
  // A rail wide enough to show every tile never scrolls, so also check when it appears or the filter changes.
  watch([trendingRail, trendingFilter], () => nextTick(loadMoreTrending))
  watch(recentRail, () => nextTick(loadMoreRecent))

  return {
    trendingFilter,
    trendingFilterBusy,
    trendingFilterError,
    loadTrendingFilter,
    setTrendingFilter,
    recentMore,
    recentItems,
    trendingMore,
    trendingItems,
    allTrendingItems,
    isHiddenTrendingStatus,
    recentRail,
    trendingRail,
    loadMoreTrending,
    loadMoreTrendingLook,
    loadMoreRecent,
    recentDetail,
  }
}
