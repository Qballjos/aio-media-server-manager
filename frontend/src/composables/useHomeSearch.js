import { computed, ref } from 'vue'
import { apiError, apiRequest as defaultApiRequest, readJson as defaultReadJson } from '../api.js'
import { BREAKPOINTS } from '../homeLayout.js'
import { t } from '../i18n/index.js'

/** Home search bar, its results popover, and the request and download flow it shares with Trending. */
export function useHomeSearch({
  snapshot,
  shownLayout,
  activeBp,
  trendingMore,
  loadSnapshot,
  apiRequest = defaultApiRequest,
  readJson = defaultReadJson,
  openTitle,
}) {
  const query = ref('')
  const results = ref([])
  const searching = ref(false)
  const searchSeerr = ref(false)
  const searchError = ref('')
  const searchedFor = ref('')
  const notice = ref('')
  const requestBusy = ref('')
  /** 'media' finds films and series; 'all' is everything Prowlarr has. */
  const searchMode = ref('media')
  const searchCategory = ref('')
  const panelOpen = ref(false)
  const holyOnly = ref(false)
  const searchPlaceholder = computed(() => {
    if (searchMode.value === 'all') return t('Search Prowlarr indexers')
    return snapshot.value.seerr?.available
      ? t('Search movies and TV to request')
      : t('Search Sonarr and Radarr')
  })
  let searchTimer = null

  let searchGen = 0

  async function runSearch() {
    const q = query.value.trim()
    const gen = ++searchGen
    if (q.length < 2) {
      results.value = []
      searchSeerr.value = false
      searchError.value = ''
      searchedFor.value = ''
      return
    }
    searching.value = true
    const params = new URLSearchParams({ q, provider: searchMode.value === 'all' ? 'prowlarr' : 'seerr' })
    if (searchMode.value === 'all' && searchCategory.value) params.set('category', searchCategory.value)
    try {
      const res = await apiRequest(`/api/homepage/search?${params}`)
      if (gen !== searchGen) return
      if (res.ok) {
        const data = await readJson(res)
        results.value = data.results || []
        searchSeerr.value = !!data.seerr
        searchError.value = data.error || ''
      } else {
        results.value = []
        searchError.value = `Search failed (HTTP ${res.status})`
      }
    } catch (err) {
      if (gen !== searchGen) return
      results.value = []
      searchError.value = err?.message || t('Search failed')
    } finally {
      if (gen === searchGen) {
        searchedFor.value = q
        searching.value = false
      }
    }
  }

  function resetResults() {
    clearTimeout(searchTimer)
    searchGen += 1
    searching.value = false
    results.value = []
    searchSeerr.value = false
    searchedFor.value = ''
    searchError.value = ''
    notice.value = ''
  }

  function setSearchMode(mode) {
    searchMode.value = mode
    searchCategory.value = ''
    panelOpen.value = mode === 'all'
    resetResults()
    // Films and series follow the field; releases wait for Enter, each search asks every indexer.
    if (mode === 'media') runSearch()
  }

  /** With HolyArrs instead of Sonarr and Radarr there are no films to find here, only releases. */
  function setHolyOnly(only) {
    holyOnly.value = only
    if (only) searchMode.value = 'all'
  }

  function setSearchCategory(category) {
    searchCategory.value = category
    if (query.value.trim().length >= 2) runSearch()
  }

  function onSearchFocus() {
    if (searchMode.value === 'all') panelOpen.value = true
  }

  function resultKey(item) {
    if (item?.source === 'prowlarr') return item.token
    return `${item?.mediaType}-${item?.mediaId}`
  }

  /** Search results open over the widgets below the greeting instead of making it taller. */
  /** A narrow search bar opens its results toward the middle of the screen, so they stay on it. */
  const searchAnchor = computed(() => {
    const item = shownLayout.value.find((one) => one.id === 'searchbar')
    const cols = BREAKPOINTS[activeBp.value].cols
    if (!item || item.w > cols / 2) return ''
    return item.x + item.w / 2 > cols / 2 ? 'is-right' : 'is-left'
  })
  const searchActive = computed(
    () => !!(searching.value || searchedFor.value || searchError.value || panelOpen.value),
  )
  const searchOpen = computed(() => !!(notice.value || searchActive.value))
  const searchRoot = ref(null)

  function closeSearch() {
    resetResults()
    panelOpen.value = false
    searchCategory.value = ''
    if (!holyOnly.value) searchMode.value = 'media'
  }

  function clearSearchQuery() {
    query.value = ''
    resetResults()
  }

  /** Results float over Home; a click outside the bar (and its provider menu) dismisses them. */
  function onSearchPointerDown(event) {
    if (!searchOpen.value) return
    const target = event.target
    if (!(target instanceof Element)) return
    if (searchRoot.value?.contains(target)) return
    if (target.closest('.ui-select-menu, .modal-backdrop, .modal-content, dialog')) return
    closeSearch()
  }

  function onQueryInput() {
    notice.value = ''
    clearTimeout(searchTimer)
    if (searchMode.value === 'media') searchTimer = setTimeout(runSearch, 280)
  }

  /** Prowlarr results download at once; a Seerr title opens its card. */
  async function requestTitle(item) {
    if (!item?.can_request) return
    if (item.source === 'prowlarr') await downloadRelease(item)
    else openTitle(item)
  }

  async function submitRequest(item, extra = {}) {
    const key = resultKey(item)
    requestBusy.value = key
    notice.value = ''
    try {
      const res = await apiRequest('/api/homepage/request', {
        method: 'POST',
        body: JSON.stringify({
          mediaType: item.mediaType,
          mediaId: item.mediaId,
          ...extra,
        }),
      })
      const data = await readJson(res)
      if (res.ok && data.ok !== false) {
        notice.value = data.detail || t('Request submitted.')
        if (item.mediaType === 'movie') {
          item.status = 'requested'
          item.can_request = false
          trendingMore.value = trendingMore.value.map((result) =>
            resultKey(result) === key ? { ...result, status: 'requested', can_request: false } : result,
          )
        }
        loadSnapshot(true)
        return { ok: true }
      }
      if (res.status === 409 && Array.isArray(data.detail?.seasons)) {
        return { ok: false, detail: t('Some seasons can no longer be requested.'), seasons: data.detail.seasons }
      }
      return { ok: false, detail: apiError(data, t('Request failed.')) }
    } catch (err) {
      return { ok: false, detail: err.message || t('Request failed.') }
    } finally {
      requestBusy.value = ''
    }
  }

  async function downloadRelease(item) {
    const key = resultKey(item)
    requestBusy.value = key
    notice.value = ''
    try {
      const res = await apiRequest('/api/homepage/grab', {
        method: 'POST',
        body: JSON.stringify({ token: item.token }),
      })
      const data = await readJson(res)
      if (res.ok && data.ok !== false) {
        notice.value = data.detail || t('Sent to the download client.')
        item.status = 'requested'
        item.can_request = false
        return
      }
      notice.value = apiError(data, t('Download failed.'))
    } catch (err) {
      notice.value = err.message || t('Download failed.')
    } finally {
      requestBusy.value = ''
    }
  }
  return {
    searchMode,
    searchCategory,
    searchActive,
    setSearchMode,
    setSearchCategory,
    setHolyOnly,
    onSearchFocus,
    query,
    results,
    searching,
    searchSeerr,
    searchError,
    searchedFor,
    notice,
    requestBusy,
    searchPlaceholder,
    runSearch,
    onQueryInput,
    resultKey,
    searchAnchor,
    searchOpen,
    searchRoot,
    closeSearch,
    clearSearchQuery,
    onSearchPointerDown,
    requestTitle,
    submitRequest,
  }
}
