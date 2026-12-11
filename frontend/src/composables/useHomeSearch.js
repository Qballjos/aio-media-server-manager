import { computed, ref } from 'vue'
import { apiError, apiRequest as defaultApiRequest, readJson as defaultReadJson } from '../api.js'
import { BREAKPOINTS } from '../homeLayout.js'
import { t } from '../i18n/index.js'

const SEARCH_PROVIDER_KEY = 'amm-home-search-provider'

/** Home search bar, its results popover, and the request and download flow it shares with Trending. */
export function useHomeSearch({
  snapshot,
  shownLayout,
  activeBp,
  trendingMore,
  loadSnapshot,
  apiRequest = defaultApiRequest,
  readJson = defaultReadJson,
}) {
  const query = ref('')
  const results = ref([])
  const searching = ref(false)
  const searchSeerr = ref(false)
  const searchError = ref('')
  const searchedFor = ref('')
  const notice = ref('')
  const requestBusy = ref('')
  const requestChoice = ref(null)
  const searchProvider = ref(
    (() => {
      try {
        return localStorage.getItem(SEARCH_PROVIDER_KEY) === 'prowlarr' ? 'prowlarr' : 'seerr'
      } catch (_) {
        return 'seerr'
      }
    })(),
  )
  const searchPlaceholder = computed(() => {
    if (searchProvider.value === 'prowlarr') return t('Search Prowlarr indexers')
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
    const provider = searchProvider.value === 'prowlarr' ? 'prowlarr' : 'seerr'
    try {
      const res = await apiRequest(`/api/homepage/search?q=${encodeURIComponent(q)}&provider=${provider}`)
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

  function onProviderChange() {
    try {
      localStorage.setItem(SEARCH_PROVIDER_KEY, searchProvider.value)
    } catch (_) {
      /* the choice still applies for this visit */
    }
    results.value = []
    searchedFor.value = ''
    searchError.value = ''
    notice.value = ''
    if (query.value.trim().length >= 2) runSearch()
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
  const searchOpen = computed(
    () => !!(notice.value || searchError.value || searching.value || searchedFor.value),
  )
  const searchRoot = ref(null)

  function closeSearch() {
    clearTimeout(searchTimer)
    searchGen += 1
    searching.value = false
    results.value = []
    searchedFor.value = ''
    searchError.value = ''
    notice.value = ''
  }

  function clearSearchQuery() {
    query.value = ''
    closeSearch()
  }

  /** Results float over Home; a click outside the bar (and its provider menu) dismisses them. */
  function onSearchPointerDown(event) {
    if (!searchOpen.value) return
    const target = event.target
    if (!(target instanceof Element)) return
    if (searchRoot.value?.contains(target)) return
    if (target.closest('.ui-select-menu, .modal-backdrop, .modal-content')) return
    closeSearch()
  }

  function onQueryInput() {
    notice.value = ''
    clearTimeout(searchTimer)
    const wait = searchProvider.value === 'prowlarr' ? 700 : 280
    searchTimer = setTimeout(runSearch, wait)
  }

  function preferredId(options, current) {
    const ids = (options || []).map((option) => option.id)
    if (ids.includes(current)) return current
    return ids[0] ?? null
  }

  function preferredPath(folders, current) {
    const paths = (folders || []).map((folder) => folder.path)
    if (paths.includes(current)) return current
    return paths[0] || ''
  }

  function choiceFromServers(item, servers) {
    const server = servers.find((one) => one.isDefault) || servers[0]
    return {
      item,
      servers,
      serverId: server?.id,
      profileId: preferredId(server?.profiles, server?.profileId),
      rootFolder: preferredPath(server?.folders, server?.rootFolder),
      languageProfileId: preferredId(server?.languages, server?.languageProfileId),
    }
  }

  function onRequestServer(serverId) {
    const choice = requestChoice.value
    if (!choice) return
    const server = choice.servers.find((one) => one.id === serverId)
    if (!server) return
    requestChoice.value = {
      ...choice,
      serverId: server.id,
      profileId: preferredId(server.profiles, server.profileId),
      rootFolder: preferredPath(server.folders, server.rootFolder),
      languageProfileId: preferredId(server.languages, server.languageProfileId),
    }
  }

  const choiceServer = computed(() => {
    const choice = requestChoice.value
    if (!choice) return null
    return choice.servers.find((one) => one.id === choice.serverId) || choice.servers[0] || null
  })

  async function requestTitle(item) {
    if (!item?.can_request) return
    if (item.source === 'prowlarr') {
      await downloadRelease(item)
      return
    }
    if (requestBusy.value) return
    const choice = { ...choiceFromServers(item, []), loading: true, error: '', seasons: [], selected: [] }
    requestChoice.value = choice
    const current = requestChoice.value
    notice.value = ''
    try {
      const query = new URLSearchParams({ mediaType: item.mediaType, mediaId: item.mediaId })
      const response = await apiRequest(`/api/homepage/request-options?${query}`)
      const options = await readJson(response)
      if (requestChoice.value !== current) return
      if (!response.ok || options.ok === false) {
        current.error = apiError(options, t('Request failed.'))
        return
      }
      Object.assign(current, choiceFromServers(item, options.needsChoice ? options.servers || [] : []), {
        seasons: options.seasons || [],
        ready: true,
      })
    } catch (err) {
      if (requestChoice.value === current) current.error = err.message || t('Request failed.')
    } finally {
      current.loading = false
    }
  }

  async function confirmRequest() {
    const choice = requestChoice.value
    const server = choiceServer.value
    if (!choice?.ready || requestBusy.value) return
    const extra = {}
    if (choice.item.mediaType === 'tv') {
      if (!choice.selected.length) return
      extra.seasons = choice.selected
    }
    if (server) {
      extra.serverId = choice.serverId
      if (choice.profileId != null && server.profiles?.length) extra.profileId = choice.profileId
      if (choice.rootFolder && server.folders?.length) extra.rootFolder = choice.rootFolder
      if (choice.languageProfileId != null && (server.languages?.length || 0) > 1) {
        extra.languageProfileId = choice.languageProfileId
      }
    }
    const ok = await submitRequest(choice.item, extra)
    if (ok) requestChoice.value = null
    else if (requestChoice.value) requestChoice.value.error = notice.value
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
        return true
      }
      if (res.status === 409 && Array.isArray(data.detail?.seasons) && requestChoice.value?.item === item) {
        const choice = requestChoice.value
        choice.seasons = data.detail.seasons
        choice.selected = choice.selected.filter((season) => choice.seasons.includes(season))
        notice.value = t('Some seasons can no longer be requested.')
      } else {
        notice.value = apiError(data, t('Request failed.'))
      }
      return false
    } catch (err) {
      notice.value = err.message || t('Request failed.')
      return false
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
    searchProvider,
    query,
    results,
    searching,
    searchSeerr,
    searchError,
    searchedFor,
    notice,
    requestBusy,
    requestChoice,
    searchPlaceholder,
    runSearch,
    onProviderChange,
    onQueryInput,
    resultKey,
    searchAnchor,
    searchOpen,
    searchRoot,
    closeSearch,
    clearSearchQuery,
    onSearchPointerDown,
    onRequestServer,
    choiceServer,
    requestTitle,
    confirmRequest,
  }
}
