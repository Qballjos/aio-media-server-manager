import { computed, ref, watch } from 'vue'
import { apiRequest as defaultApiRequest, readJson as defaultReadJson } from '../api.js'
import { t } from '../i18n/index.js'
import { regionLocale } from '../regionLocale.js'

const SORT_KEY = 'amm-downloads-sort'
// Stuck items (no peers, files gone, paused) never move; list what is moving and count the rest.
// Paused by Pause all is different: then the list shows everything.
const STUCK_STATUSES = {
  Stalled: 'stalled',
  'Missing files': 'missing files',
  Paused: 'paused',
  Error: 'error',
}

/** Download queue, filters, pause and removal for the Home Downloading widget. */
export function useHomeDownloads({ snapshot, apiRequest = defaultApiRequest, readJson = defaultReadJson }) {
  const downloadsFresh = ref(false)
  const downloadPause = ref({ paused: false, resume_at: null })
  // The pause menu acts on pick and then shows its placeholder again.
  const pauseFor = ref('')
  const pauseBusy = ref(false)
  const downloadFilter = ref('all')
  const downloadSort = ref(
    (() => {
      try {
        return localStorage.getItem(SORT_KEY) || 'queue'
      } catch (_) {
        return 'queue'
      }
    })(),
  )
  // Stable sort, so equal percentages keep their queue order.
  const sortedDownloads = computed(() => {
    const list = [...snapshot.value.downloads]
    if (downloadSort.value === 'queue') return list
    const dir = downloadSort.value === 'asc' ? 1 : -1
    return list.sort((a, b) => dir * ((a.progress || 0) - (b.progress || 0)))
  })
  const movingDownloads = computed(() =>
    downloadPause.value.paused
      ? sortedDownloads.value
      : sortedDownloads.value.filter((item) => !(item.status in STUCK_STATUSES)),
  )
  const problemDownloads = computed(() =>
    sortedDownloads.value.filter((item) => item.status in STUCK_STATUSES && item.status !== 'Paused'),
  )
  const stuckItems = computed(() => {
    if (downloadFilter.value === 'problems') return problemDownloads.value
    if (downloadPause.value.paused) return []
    return [...problemDownloads.value, ...sortedDownloads.value.filter((item) => item.status === 'Paused')]
  })
  const stuckSummary = computed(() => {
    const counts = {}
    for (const item of stuckItems.value) {
      const label = STUCK_STATUSES[item.status]
      counts[label] = (counts[label] || 0) + 1
    }
    return Object.entries(counts)
      .map(([label, n]) => `${n} ${t(label)}`)
      .join(' · ')
  })
  const removeBusy = ref(new Set())

  /** Sonarr/Radarr blocklist a removed download and search for another release; the rest leave the client. */
  async function removeDownloads(items, confirmFirst = false) {
    const list = items.filter((item) => item.download_id)
    if (!list.length) return
    if (
      confirmFirst &&
      !window.confirm(
        t('Remove {count} stuck downloads? Sonarr and Radarr search for another release.', {
          count: list.length,
        }),
      )
    )
      return
    removeBusy.value = new Set([...removeBusy.value, ...list.map((item) => item.download_id)])
    try {
      await apiRequest('/api/downloads/remove', {
        method: 'POST',
        body: JSON.stringify({
          items: list.map((item) => ({ source: item.source, download_id: item.download_id })),
        }),
      })
    } catch (_) {
      /* the next poll shows what is left */
    } finally {
      const next = new Set(removeBusy.value)
      for (const item of list) next.delete(item.download_id)
      removeBusy.value = next
      loadDownloads()
    }
  }
  watch(downloadSort, (value) => {
    try {
      localStorage.setItem(SORT_KEY, value)
    } catch (_) {
      /* only this session remembers it */
    }
  })
  const pausedLabel = computed(() => {
    const at = downloadPause.value.resume_at
    if (!at) return t('Paused until you resume')
    const time = new Date(at * 1000).toLocaleTimeString(regionLocale(), {
      hour: '2-digit',
      minute: '2-digit',
    })
    return t('Paused · resumes {time}', { time })
  })
  /** How far the moving downloads are together, for the small Downloading card. */
  const downloadsProgress = computed(() => {
    const list = movingDownloads.value
    if (!list.length) return 0
    return Math.round(list.reduce((sum, item) => sum + (Number(item.progress) || 0), 0) / list.length)
  })

  async function pauseDownloadsFor(choice) {
    if (!choice) return
    pauseFor.value = choice
    await setDownloadsPaused(true)
    pauseFor.value = ''
  }

  async function setDownloadsPaused(pause) {
    pauseBusy.value = true
    try {
      const body = pause ? { minutes: pauseFor.value === 'until' ? null : Number(pauseFor.value) } : {}
      const res = await apiRequest(`/api/downloads/${pause ? 'pause' : 'resume'}`, {
        method: 'POST',
        body: JSON.stringify(body),
      })
      if (res.ok) downloadPause.value = await readJson(res)
    } catch (_) {
      /* the next poll shows the real state */
    } finally {
      pauseBusy.value = false
      loadDownloads()
    }
  }

  async function loadDownloads() {
    try {
      const res = await apiRequest('/api/homepage/downloads')
      if (!res.ok) return
      const data = await readJson(res)
      snapshot.value.downloads = data.downloads || []
      if (data.pause) downloadPause.value = data.pause
      downloadsFresh.value = true
      if (Array.isArray(data.widgets) && data.widgets.length) {
        snapshot.value.widgets = [
          ...(snapshot.value.widgets || []).filter((note) => note.widget !== 'downloads'),
          ...data.widgets,
        ]
      }
    } catch (_) {
      /* keep last queue */
    }
  }

  return {
    downloadsFresh,
    downloadPause,
    pauseFor,
    pauseBusy,
    downloadFilter,
    downloadSort,
    sortedDownloads,
    movingDownloads,
    problemDownloads,
    stuckItems,
    stuckSummary,
    removeBusy,
    removeDownloads,
    pausedLabel,
    downloadsProgress,
    pauseDownloadsFor,
    setDownloadsPaused,
    loadDownloads,
  }
}
