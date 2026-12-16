import { computed, ref, watch } from 'vue'
import { apiRequest as defaultApiRequest, readJson as defaultReadJson } from '../api.js'
import { formatBytes } from '../format.js'
import { homeSnapshotCache } from '../homeSnapshotCache.js'
import { t } from '../i18n/index.js'
import { addNetSample } from '../netRates.js'
import { attentionMood, serverMood, storageMood } from '../statusMood.js'
import { regionLocale } from '../regionLocale.js'

/** Now playing, Storage, Server and Needs attention share one status call, made only while one of them is on Home or ``always`` is set. */
const STATUS_IDS = ['playing', 'storage', 'server', 'attention']
/** Per kind of download: its name and the outline icon it gets (24 × 24, stroked). */
const OTHER_KINDS = {
  music: ['Music', 'M9 18V5l12-2v13M9 18a3 3 0 1 1-6 0a3 3 0 0 1 6 0M21 16a3 3 0 1 1-6 0a3 3 0 0 1 6 0'],
  book: ['Book', 'M2 4h6a4 4 0 0 1 4 4v13a3 3 0 0 0-3-3H2zM22 4h-6a4 4 0 0 0-4 4v13a3 3 0 0 1 3-3h7z'],
  game: [
    'Game',
    'M6 11h4M8 9v4M15 12h.01M18 10h.01M17.32 5H6.68a4 4 0 0 0-3.98 3.59l-.7 6.98A3 3 0 0 0 5 19c1 0 1.6-.5 2.1-1.1L8.5 16h7l1.4 1.9c.5.6 1.1 1.1 2.1 1.1a3 3 0 0 0 3-3.43l-.7-6.98A4 4 0 0 0 17.32 5z',
  ],
  disc: ['Disc image', 'M22 12a10 10 0 1 1-20 0a10 10 0 0 1 20 0M14 12a2 2 0 1 1-4 0a2 2 0 0 1 4 0'],
  app: ['Software', 'M21 8l-9-5-9 5v8l9 5 9-5zM3 8l9 5 9-5M12 13v8'],
  archive: ['Archive', 'M3 4h18v4H3zM5 8v12h14V8M10 12h4'],
  video: ['Video', 'M3 5h18v14H3zM7 5v14M17 5v14M3 9.5h4M3 14.5h4M17 9.5h4M17 14.5h4'],
  file: ['File', 'M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zM14 2v6h6'],
}

/** Now playing, Storage, Server, Needs attention and Other downloads widgets on Home. */
export function useHomeStatus({
  snapshot,
  gridLayout,
  formatSpeed,
  always,
  apiRequest = defaultApiRequest,
  readJson = defaultReadJson,
}) {
  const hasMediaServer = computed(() =>
    (snapshot.value.apps || []).some((app) => app.name === 'jellyfin' || app.name === 'plex'),
  )
  const otherDownloads = ref([])
  const homeStatus = ref({ playing: [], server: null, storage: [], attention: [] })
  const statusLoaded = ref(false)
  const statusWanted = computed(
    () => !!always?.value || gridLayout.value.some((item) => STATUS_IDS.includes(item.id)),
  )
  const fullestVolume = computed(() => homeStatus.value.storage[0] || null)
  const fullestFree = computed(() =>
    fullestVolume.value ? formatBytes(fullestVolume.value.free).split(' ') : ['', ''],
  )
  const serverStatus = computed(() => (homeStatus.value.server ? serverMood(homeStatus.value.server) : null))
  const storageStatus = computed(() =>
    fullestVolume.value ? storageMood(fullestVolume.value.percent) : null,
  )
  const attentionStatus = computed(() => attentionMood(homeStatus.value.attention))
  // The last 30 polls (5 minutes) of network use, drawn in the Server widget; kept for the tab, like the snapshot.
  const netHistory = ref(homeSnapshotCache.netHistory || [])
  const netHoverIdx = ref(-1)
  const netPoints = computed(() => netHistory.value.filter((point) => point.rxRate != null))
  const netShown = computed(() => netPoints.value[netHoverIdx.value] || netPoints.value.at(-1) || null)
  const netChart = computed(() => {
    const points = netPoints.value
    if (points.length < 2) return null
    const first = points[0].at
    const span = points.at(-1).at - first || 1
    const top = Math.max(1, ...points.map((point) => Math.max(point.rxRate, point.txRate))) * 1.15
    // ponytail: the line stops 4% short of the right edge so the marker on the latest point is not clipped.
    const x = (point) => ((point.at - first) / span) * 96
    const y = (value) => 40 - (value / top) * 38
    const line = (key) =>
      points.map((point, i) => `${i ? 'L' : 'M'}${x(point).toFixed(2)} ${y(point[key]).toFixed(2)}`).join(' ')
    const peak = (key) => formatSpeed(Math.max(...points.map((point) => point[key]))) || '0 B/s'
    const last = points.at(-1)
    return {
      down: line('rxRate'),
      up: line('txRate'),
      downArea: `${line('rxRate')} L ${x(last).toFixed(2)} 40 L 0 40 Z`,
      upArea: `${line('txRate')} L ${x(last).toFixed(2)} 40 L 0 40 Z`,
      end: { x: x(last), down: (y(last.rxRate) / 40) * 100, up: (y(last.txRate) / 40) * 100 },
      minutes: Math.max(1, Math.round(span / 60)),
      hoverX: netHoverIdx.value >= 0 && points[netHoverIdx.value] ? x(points[netHoverIdx.value]) : null,
      label: t('Network over the last {minutes} min: download peak {download}, upload peak {upload}', {
        minutes: Math.round(span / 60) || 1,
        download: peak('rxRate'),
        upload: peak('txRate'),
      }),
    }
  })
  const netAgo = computed(() => {
    const point = netPoints.value[netHoverIdx.value]
    return point ? `${Math.round(netPoints.value.at(-1).at - point.at)} s ago` : ''
  })

  function netRate(value) {
    return value == null ? '—' : formatSpeed(value) || '0 B/s'
  }

  /** "12 MB/s" as figure and unit, for the big download number. */
  function netParts(value) {
    return value == null ? ['—', ''] : netRate(value).split(' ')
  }

  function onNetHover(event) {
    const box = event.currentTarget.getBoundingClientRect()
    const points = netPoints.value
    if (points.length < 2 || !box.width) return
    const first = points[0].at
    const at = first + ((event.clientX - box.left) / (box.width * 0.96)) * (points.at(-1).at - first)
    let best = 0
    points.forEach((point, i) => {
      if (Math.abs(point.at - at) < Math.abs(points[best].at - at)) best = i
    })
    netHoverIdx.value = best
  }

  /** Poll other downloads only when the widget is in the saved layout. */
  const otherLoaded = ref(false)
  const otherWanted = computed(() => gridLayout.value.some((item) => item.id === 'other'))

  function otherKind(item) {
    return OTHER_KINDS[item.kind] || OTHER_KINDS.file
  }

  function otherMeta(item) {
    const when =
      item.done && item.when
        ? new Date(item.when * 1000).toLocaleDateString(regionLocale(), { day: 'numeric', month: 'short' })
        : ''
    return [item.size ? formatBytes(item.size) : '', item.source, item.done ? when : item.status]
      .filter(Boolean)
      .join(' · ')
  }

  async function loadOther() {
    if (!otherWanted.value) return
    try {
      const res = await apiRequest('/api/homepage/other-downloads')
      if (!res.ok) return
      otherDownloads.value = (await readJson(res)).items || []
      otherLoaded.value = true
    } catch (_) {
      /* keep the last list */
    }
  }

  async function loadStatus() {
    if (!statusWanted.value) return
    try {
      const res = await apiRequest('/api/homepage/status')
      if (!res.ok) return
      const data = await readJson(res)
      homeStatus.value = {
        playing: data.playing || [],
        server: data.server || null,
        storage: data.storage || [],
        attention: data.attention || [],
      }
      const net = data.server?.network
      if (net && data.server.sampled_at) {
        netHistory.value = addNetSample(netHistory.value, {
          at: data.server.sampled_at,
          rx: net.rx_bytes,
          tx: net.tx_bytes,
        })
        homeSnapshotCache.netHistory = netHistory.value
      }
      statusLoaded.value = true
    } catch (_) {
      /* keep the last status */
    }
  }

  function upFor(seconds) {
    const days = Math.floor(seconds / 86400)
    if (days) return t(days === 1 ? '{count} day' : '{count} days', { count: days })
    const hours = Math.floor(seconds / 3600)
    return hours ? `${hours} h` : `${Math.max(1, Math.floor(seconds / 60))} min`
  }

  watch(statusWanted, (wanted) => {
    if (wanted) loadStatus()
  })
  watch(otherWanted, (wanted) => {
    if (wanted) loadOther()
  })

  return {
    hasMediaServer,
    otherDownloads,
    homeStatus,
    statusLoaded,
    fullestVolume,
    fullestFree,
    serverStatus,
    storageStatus,
    attentionStatus,
    netHoverIdx,
    netShown,
    netChart,
    netAgo,
    netRate,
    netParts,
    onNetHover,
    otherLoaded,
    otherKind,
    otherMeta,
    loadOther,
    loadStatus,
    upFor,
  }
}
