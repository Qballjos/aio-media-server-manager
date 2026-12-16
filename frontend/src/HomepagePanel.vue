<script setup>
import StreamingAvailability from './StreamingAvailability.vue'
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { appIconSrc } from './appIcons.js'
import { youtubeIdFromUrl } from './trailer.js'
import { apiError, apiRequest, readJson } from './api.js'
import { appWebUrl } from './appWebUrl.js'
import { cleanReleaseTitle } from './releaseTitle.js'
import {
  clearHomeCache,
  feedSignal,
  homeSnapshotCache,
  partialRetryDelay,
  readHomeFeed,
  setHomeCacheScope,
  writeHomeFeed,
} from './homeSnapshotCache.js'
import {
  BP_ORDER,
  BREAKPOINTS,
  GRID_IDS,
  WIDGETS,
  holyHome,
  collapseEmptyRows,
  dockHidden,
  firstFree,
  fitItem,
  homeEditing,
  homeGrid,
  homeGridSaves,
  layoutFor,
  resolve,
  restoreGrid,
  saveGridLayout,
  setHolyarrsHidden,
  viewportBp,
  withHolyarrs,
} from './homeLayout.js'
import UiSelect from './UiSelect.vue'
import HolyarrsWidget from './HolyarrsWidget.vue'
import HolyarrsFeed from './HolyarrsFeed.vue'
import ArrAgenda from './ArrAgenda.vue'
import ArrTrending from './ArrTrending.vue'
import CalendarFeed from './CalendarFeed.vue'
import HomeEditBar from './HomeEditBar.vue'
import HomeGreeting from './HomeGreeting.vue'
import HomeGrid from './HomeGrid.vue'
import HomePoster from './HomePoster.vue'
import HomeGridSheet from './HomeGridSheet.vue'
import HomeWidgetPicker from './HomeWidgetPicker.vue'
import HomeLooksMedia from './HomeLooksMedia.vue'
import HomeLooksPlanned from './HomeLooksPlanned.vue'
import HomeLooksStatus from './HomeLooksStatus.vue'
import * as looks from './homeLooks.js'
import PullToRefresh from './PullToRefresh.vue'
import { openApp } from './appOpen.js'
import { clock, locationText, playBadge, runtime } from './nowPlaying.js'
import { startGuardedInterval } from './pageVisible.js'
import { formatBytes, formatUptime } from './format.js'
import { t } from './i18n/index.js'
import { useHomeDownloads } from './composables/useHomeDownloads.js'
import { useHomeRails } from './composables/useHomeRails.js'
import { useNewLooks, useRequestLooks, useUpcomingLooks } from './composables/useLookFeeds.js'
import { useHomeRequests } from './composables/useHomeRequests.js'
import { useHomeSearch } from './composables/useHomeSearch.js'
import { useHomeStatus } from './composables/useHomeStatus.js'
import { MOOD_COLORS } from './statusMood.js'
import { readHomepageWidgetDebug, HOMEPAGE_WIDGET_DEBUG_EVENT } from './homepageDebug.js'
import { trapDialogTab } from './dialogFocus.js'

const props = defineProps({
  systemInfo: { type: Object, default: null },
  username: { type: String, default: '' },
  firstName: { type: String, default: '' },
})
const emit = defineEmits(['manage'])
const route = useRoute()

function subdomainFor(appName) {
  const row = (props.systemInfo?.public_app_hostnames || {})[appName]
  return row && row.enabled ? row.subdomain : ''
}

/** Keep path/hash from the API link; swap host for LAN vs Cloudflare subdomains. */
function publicAppUrl(appName, port, currentUrl = '') {
  const base = appWebUrl({
    appName,
    port,
    baseDomain: props.systemInfo?.public_app_base_domain || '',
    subdomain: subdomainFor(appName),
  })
  if (!currentUrl) return base
  try {
    const old = new URL(currentUrl, window.location.origin)
    const next = new URL(base)
    return `${next.origin}${old.pathname}${old.search}${old.hash}`
  } catch {
    return base
  }
}

function withPublicUrls(item, appName) {
  if (!item || typeof item !== 'object') return item
  const port = Number((snapshot.value.apps || []).find((app) => app.name === appName)?.port || 0)
  if (!port && !item.url) return item
  return {
    ...item,
    url: publicAppUrl(appName, port || item.port || 0, item.url || ''),
  }
}
const emptySnapshot = () => ({
  apps: [],
  calendar: [],
  downloads: [],
  recent: [],
  requests: [],
  trending: [],
  seerr: { available: false, url: null },
  vpn: null,
  widgets: [],
  waiting: [],
})

// Cached feeds belong to this signed-in user only; another user (or a sign-out) starts empty.
setHomeCacheScope(props.username)
const snapshot = ref(homeSnapshotCache.snapshot || emptySnapshot())
const installJobs = ref({})
/** Job states during which an app is being installed, set up or updated. */
const BUSY_JOBS = ['queued', 'installing', 'configuring', 'updating']
const progressNow = ref(Date.now() / 1000)
const loading = ref(!homeSnapshotCache.snapshot)
const snapshotError = ref('')
// Widgets still on their way while the snapshot request is in flight, or while the server is still
// collecting. A failed or timed-out request (snapshotError) ends the wait, so widgets show their empty state.
const widgetsPending = computed(() => loading.value || (!snapshotError.value && !!snapshot.value.partial))
let partialAttempts = 0
let partialTimer = null
const widgetDebug = ref(false)
const {
  downloadsFresh,
  downloadPause,
  pauseFor,
  pauseBusy,
  downloadFilter,
  downloadSort,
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
} = useHomeDownloads({ snapshot, apiRequest, readJson })
const {
  requestsFilter,
  requestAvailability,
  pendingRequests,
  reviewDialog,
  pendingReview,
  reviewBusy,
  reviewError,
  reviewNotice,
  openRequestReview,
  reviewRequest,
  requestsWindowStart,
  requestItems,
  requestsWindowItems,
  scrollRequests,
  requestsRail,
} = useHomeRequests({ snapshot, loadSnapshot, mediaTypeMatches, withPublicUrls, apiRequest })
const {
  trendingFilter,
  trendingFilterBusy,
  trendingFilterError,
  loadTrendingFilter,
  setTrendingFilter,
  recentItems,
  trendingMore,
  trendingDetail,
  trailerPlayer,
  trendingItems,
  allTrendingItems,
  closeTrending,
  closeTrailer,
  openTrailer,
  openTrending,
  trendingRatings,
  recentRail,
  trendingRail,
  loadMoreTrending,
  loadMoreTrendingLook,
  loadMoreRecent,
  recentDetail,
} = useHomeRails({ snapshot, withPublicUrls, mediaTypeMatches, apiRequest, readJson })
let poll = null
let downloadsPoll = null
let statusPoll = null
let topPoll = null
let otherPoll = null
let installPoll = null

const hasCalendarSource = computed(() =>
  (snapshot.value.apps || []).some((app) => app.name === 'sonarr' || app.name === 'radarr'),
)
// HolyArrs does its own requests, calendar and discovery, so those widgets have nothing to read.
const holyApp = computed(() => (snapshot.value.apps || []).find((app) => app.name === 'holyarrs'))
// While the old apps are still there (to import from), their widgets stay.
const holyOnly = computed(
  () =>
    !!holyApp.value && !snapshot.value.apps.some((app) => ['sonarr', 'radarr', 'seerr'].includes(app.name)),
)
watch(holyOnly, (only) => (holyHome.value = only), { immediate: true })
/** Widgets that only make sense with HolyArrs installed. */
const HOLY_WIDGETS = ['holyarrs', 'holynew', 'holysoon', 'holyasks']
const holyFeed = ref({ new: [], soon: [], asks: [], waiting: 0, ...(readHomeFeed('holyarrs') || {}) })
let holyPoll = null
async function loadHolyarrs() {
  if (!holyApp.value) return
  try {
    const res = await apiRequest('/api/homepage/holyarrs', { signal: feedSignal() })
    if (res.ok) {
      const data = await readJson(res)
      holyFeed.value = data
      writeHomeFeed('holyarrs', data)
    }
  } catch (_) {
    /* the widgets keep what they had */
  }
}
watch(holyApp, (app) => app && loadHolyarrs())

/** The same three widgets drawn from Sonarr, Radarr and Seerr; each needs the apps that feed it. */
const ARR_WIDGETS = { arrnew: ['sonarr', 'radarr'], arrsoon: ['sonarr', 'radarr'], arrasks: ['seerr'], arrbusy: ['sonarr', 'radarr'], arragenda: ['sonarr', 'radarr'], arrtrending: ['seerr'], arrbrief: ['sonarr', 'radarr', 'seerr'] }
const hasApp = (names) => (snapshot.value.apps || []).some((app) => names.includes(app.name))
const arrFeed = ref({ new: [], soon: [], asks: [], waiting: 0, links: {}, queue: [], counts: {}, agenda: [], ...(readHomeFeed('arrs') || {}) })
let arrPoll = null
async function loadArrs() {
  if (!hasApp(['sonarr', 'radarr', 'seerr'])) return
  try {
    const res = await apiRequest('/api/homepage/arrs', { signal: feedSignal() })
    if (res.ok) {
      const data = await readJson(res)
      arrFeed.value = data
      writeHomeFeed('arrs', data)
    }
  } catch (_) {
    /* the widgets keep what they had */
  }
}
watch(
  () => hasApp(['sonarr', 'radarr', 'seerr']),
  (has) => has && loadArrs(),
)
const holyArrReplaced = computed(() => {
  const noArr =Object.keys(ARR_WIDGETS).filter((id) => !hasApp(ARR_WIDGETS[id]) || holyOnly.value)
  if (!holyApp.value) return [...HOLY_WIDGETS, ...noArr]
  if (!holyOnly.value) return noArr
  const gone = ['recent', 'requests', 'trending', 'approvals']
  // Search is left with Prowlarr only.
  if (!snapshot.value.apps.some((app) => app.name === 'prowlarr')) gone.push('searchbar')
  return [...gone, ...noArr]
})
/** The looks added with the picker, by the component that draws them. Ids match WIDGETS in homeGrid.js. */
const MEDIA_LOOKS = ['newCarousel', 'newBillboard', 'newPosters', 'newBanners', 'newSpotlight']
const TOP_LOOKS = ['trendTop', 'trendTopTv']
const TREND_LOOKS = ['trendMosaic', 'trendSpotlight']
const PLANNED_LOOKS = ['reqPipeline', 'reqTiles', 'calWeek', 'calNext']
const STATUS_LOOKS = ['dlPosters', 'dlSpeed', 'playBackdrop']
const SYSTEM_LOOKS = ['sysStrip']
const NEW_LOOK_IDS = [...MEDIA_LOOKS, ...TOP_LOOKS, ...TREND_LOOKS, ...PLANNED_LOOKS, ...STATUS_LOOKS, ...SYSTEM_LOOKS]
/** Looks that read the status call; a placed one, or the open picker, keeps it running. */
const STATUS_LOOK_IDS = ['playBackdrop', ...SYSTEM_LOOKS]

// Wrapped so the replaced list can also hide the new looks that have no data source here.
const unavailableNewLooks = computed(() =>
  looks
    .unavailableLooks({
      apps: (snapshot.value.apps || []).map((app) => app.name),
      holyOnly: holyOnly.value,
      hasMediaServer: hasMediaServer.value,
      seerr: !!snapshot.value.seerr?.available,
    })
    .filter((id) => NEW_LOOK_IDS.includes(id)),
)
const replacedWidgets = computed(() => [...holyArrReplaced.value, ...unavailableNewLooks.value])
const hasWidgets = computed(
  () =>
    holyApp.value ||
    shownLayout.value.some((item) => NEW_LOOK_IDS.includes(item.id) && newLookContent.value[item.id]) ||
    snapshot.value.calendar.length ||
    snapshot.value.downloads.length ||
    otherDownloads.value.length ||
    snapshot.value.recent.length ||
    snapshot.value.requests.length ||
    snapshot.value.trending.length ||
    hasMediaServer.value ||
    hasCalendarSource.value ||
    snapshot.value.seerr.available,
)
const editing = homeEditing
const dockElement = ref(null)
const dockHeight = ref(72)
let dockObserver = null
let dockMotion
let dockFrame = 0
let dockLastFrame = 0
let dockTiles = []
let dockPointerX = null
let dockVisualX = 0
let dockStrength = 0

function measureDock(row) {
  dockTiles = Array.from(row.children, (app) => {
    const { left, width } = app.getBoundingClientRect()
    return { tile: app.firstElementChild, center: left + width / 2, width }
  })
}

function magnifyDock(event) {
  if (event.pointerType === 'touch') return
  dockMotion ??= window.matchMedia(
    '(hover: hover) and (pointer: fine) and (prefers-reduced-motion: no-preference)',
  )
  if (!dockMotion.matches) return

  const row = event.currentTarget
  if (dockPointerX === null || dockTiles.length !== row.children.length) measureDock(row)
  if (!dockStrength) dockVisualX = event.clientX
  dockPointerX = event.clientX
  queueDockFrame()
}

function queueDockFrame() {
  if (!dockFrame) dockFrame = requestAnimationFrame(animateDock)
}

function animateDock(now) {
  dockFrame = 0
  if (!dockMotion?.matches) {
    clearDockMagnification()
    return
  }
  const blend = 1 - Math.exp(-(dockLastFrame ? Math.min(50, now - dockLastFrame) : 16) / 42)
  dockLastFrame = now
  const targetStrength = dockPointerX === null ? 0 : 1
  const targetX = dockPointerX ?? dockVisualX
  dockStrength += (targetStrength - dockStrength) * blend
  dockVisualX += (targetX - dockVisualX) * blend
  const settled = Math.abs(targetStrength - dockStrength) < 0.003 && Math.abs(targetX - dockVisualX) < 0.25
  if (settled) {
    dockStrength = targetStrength
    dockVisualX = targetX
    dockLastFrame = 0
  }
  if (!dockStrength) {
    clearDockMagnification()
    return
  }

  for (const { tile, center, width } of dockTiles) {
    const distance = center - dockVisualX
    const proximity = Math.max(0, 1 - Math.abs(distance) / (2.1 * width))
    const lift = proximity * proximity * (3 - 2 * proximity) * dockStrength
    const shift = Math.sign(distance) * proximity * (1 - proximity) * width * 0.58 * dockStrength
    tile.style.setProperty('--dock-magnification', `translate3d(${shift}px, 0, 0) scale(${1 + 0.36 * lift})`)
  }
  if (!settled) queueDockFrame()
}

function releaseDock() {
  dockPointerX = null
  if (dockStrength) queueDockFrame()
  else clearDockMagnification()
}

function onDockScroll(event) {
  if (dockPointerX === null) return
  measureDock(event.currentTarget)
  queueDockFrame()
}

function clearDockMagnification() {
  cancelAnimationFrame(dockFrame)
  dockFrame = 0
  dockLastFrame = 0
  dockStrength = 0
  dockPointerX = null
  for (const { tile } of dockTiles) tile.style.removeProperty('--dock-magnification')
  dockTiles = []
}

// Reserve the real dock height, including any installation or health notices.
watch(dockElement, (element) => {
  dockObserver?.disconnect()
  clearDockMagnification()
  if (!element) return
  dockObserver = new ResizeObserver(() => {
    dockHeight.value = element.getBoundingClientRect().height
    const row = element.querySelector('.home-dock-row')
    if (row && dockPointerX !== null) {
      measureDock(row)
      queueDockFrame()
    }
  })
  dockObserver.observe(element)
})
const showWidgets = computed(() => hasWidgets.value || widgetDebug.value || editing.value)

/** Edit mode can show a smaller screen's layout on this one; outside it Home follows the window. */
const previewBp = ref('')
const activeBp = computed(() => (editing.value && previewBp.value) || viewportBp.value)
const previewOptions = computed(() => BP_ORDER.slice(0, BP_ORDER.indexOf(viewportBp.value) + 1))
const previewing = computed(() => activeBp.value !== viewportBp.value)
/** A widget just added lights up for a moment. */
const highlight = ref('')
const gridLayout = computed(() => {
  const layout = layoutFor(activeBp.value)
  return holyApp.value ? withHolyarrs(layout, activeBp.value) : layout
})

/** Outside edit mode a widget shows when there is something in it, or it is still loading. */
const widgetHasContent = computed(() => {
  const s = snapshot.value
  return {
    ...newLookContent.value,
    greeting: true,
    searchbar: true,
    holyarrs: true,
    holynew: holyFeed.value.new.length > 0,
    holysoon: holyFeed.value.soon.length > 0,
    holyasks: holyFeed.value.asks.length > 0,
    arrnew: arrFeed.value.new.length > 0,
    arrsoon: arrFeed.value.soon.length > 0,
    arrasks: arrFeed.value.asks.length > 0,
    arrbusy: arrFeed.value.queue.length > 0,
    arragenda: (arrFeed.value.agenda || []).length > 0,
    arrtrending: !!(s.trending.length || (s.seerr.available && isPending('trending'))),
    arrbrief: !!(arrFeed.value.soon.length || arrFeed.value.counts?.running),
    recent: !!(s.recent.length || (hasMediaServer.value && isPending('recent'))),
    requests: !!(s.requests.length || (s.seerr.available && isPending('requests'))),
    trending: !!(s.trending.length || (s.seerr.available && isPending('trending'))),
    calendar: hasCalendarSource.value,
    approvals: pendingRequests.value.length > 0,
    downloads: !!(s.downloads.length || downloadPause.value.paused || holyOnly.value),
    playing: hasMediaServer.value,
    storage: true,
    server: true,
    attention: true,
    other: !!(otherDownloads.value.length || holyOnly.value),
  }
})
// Empty widgets leave Home outside edit mode, and the rows they had to themselves close up.
const shownLayout = computed(() => {
  const layout = gridLayout.value.filter((item) => !replacedWidgets.value.includes(item.id))
  if (editing.value) return layout
  return collapseEmptyRows(layout.filter((item) => widgetDebug.value || widgetHasContent.value[item.id]))
})

function onGridChange(layout) {
  saveGridLayout(activeBp.value, layout)
}

/** While arranging: the Add widget or widget sheet, and the note after a removal. */
const sheet = ref(null)
const sheetItem = computed(() =>
  sheet.value?.mode === 'widget' ? gridLayout.value.find((item) => item.id === sheet.value.id) || null : null,
)
/** What the picker offers, one id per entry: the count and the "On desktop" hints follow it exactly. */
const missingIds = computed(() =>
  pickerCategories.value
    .flatMap((category) => category.entries.map((entry) => entry.id))
    .filter((id) => !gridLayout.value.some((item) => item.id === id)),
)
const elsewhere = computed(() => {
  const out = {}
  for (const id of missingIds.value) {
    out[id] = BP_ORDER.filter(
      (bp) => bp !== activeBp.value && layoutFor(bp).some((item) => item.id === id),
    ).map((bp) => BREAKPOINTS[bp].label)
  }
  return out
})
const notOn = computed(() => missingIds.value.filter((id) => elsewhere.value[id].length).length)
const toast = ref(null)
let toastTimer = null

function showToast(text, undo) {
  clearTimeout(toastTimer)
  toast.value = { text, undo }
  toastTimer = setTimeout(() => {
    toast.value = null
  }, 5000)
}

function undoToast() {
  const undo = toast.value?.undo
  clearTimeout(toastTimer)
  toast.value = null
  undo?.()
}

function removeWidget(id) {
  const before = JSON.parse(JSON.stringify(homeGrid.value))
  saveGridLayout(
    activeBp.value,
    gridLayout.value.filter((item) => item.id !== id),
  )
  if (sheet.value?.id === id) sheet.value = null
  if (id === 'holyarrs') setHolyarrsHidden(true)
  showToast(
    t('{name} removed from {size}', {
      name: t(WIDGETS[id].label),
      size: t(BREAKPOINTS[activeBp.value].label),
    }),
    () => {
      restoreGrid(before)
      if (id === 'holyarrs') setHolyarrsHidden(false)
    },
  )
}

function openWidget(id) {
  sheet.value = { mode: 'widget', id }
}

/**
 * A widget lands in the first free spot of each chosen screen size and lights up. The size chosen in the picker applies
 * to the screen being arranged; the other sizes take their own default. The picker stays open.
 */
function addWidget(id, size = null, everySize = false) {
  if (id === 'holyarrs') setHolyarrsHidden(false)
  for (const bp of everySize ? BP_ORDER : [activeBp.value]) {
    const layout = layoutFor(bp)
    if (layout.some((item) => item.id === id)) continue
    const cols = BREAKPOINTS[bp].cols
    const [w, h] = size && bp === activeBp.value ? size : WIDGETS[id].size[bp]
    const fitted = fitItem({ id, x: 0, y: 0, w, h }, cols)
    saveGridLayout(bp, [...layout, { ...fitted, ...firstFree(layout, fitted.w, fitted.h, cols) }])
  }
  highlight.value = id
  setTimeout(() => {
    if (highlight.value === id) highlight.value = ''
  }, 1800)
}

function resizeWidget(w, h) {
  const item = sheetItem.value
  if (!item) return
  const cols = BREAKPOINTS[activeBp.value].cols
  const width = Math.min(w, cols)
  saveGridLayout(
    activeBp.value,
    resolve(
      gridLayout.value,
      item.id,
      { ...item, w: width, h, x: Math.min(item.x, cols - width) },
      cols,
      null,
    ),
  )
}

function onArrangeKey(event) {
  if (event.key !== 'Escape' || event.defaultPrevented) return
  if (requestChoice.value) {
    if (!requestBusy.value) requestChoice.value = null
    return
  }
  if (trailerPlayer.value) {
    closeTrailer()
    return
  }
  if (trendingDetail.value) {
    trendingDetail.value = null
    return
  }
  if (searchOpen.value) {
    closeSearch()
    return
  }
  if (editing.value && !sheet.value) editing.value = false
}

/** One line under the greeting: what is moving and what needs a look. */
const heroSummary = computed(() => {
  const parts = []
  const n = movingDownloads.value.length
  if (downloadPause.value.paused) parts.push(pausedLabel.value)
  else if (n === 1) parts.push(t('{n} download on the way', { n }))
  else if (n) parts.push(t('{n} downloads on the way', { n }))
  const sick = (snapshot.value.apps || []).filter((app) => app.sick).map((app) => app.display_name)
  if (sick.length === 1) parts.push(t('{names} needs a look', { names: sick[0] }))
  else if (sick.length) parts.push(t('{names} need a look', { names: sick.join(', ') }))
  if (!parts.length)
    parts.push(snapshot.value.apps?.length ? t('Everything is running.') : t('Nothing running yet.'))
  return parts.join('. ').replace(/\.?$/, '.')
})
const totalSpeed = computed(() => {
  // SABnzbd repeats the queue speed on every slot, torrent clients report per torrent: max per Usenet source, sum for the rest.
  const bySource = {}
  for (const item of movingDownloads.value) {
    const bps = Number(item.speed_bps) || 0
    const key = String(item.source || '')
    bySource[key] =
      key === 'sabnzbd' || key === 'nzbget' ? Math.max(bySource[key] || 0, bps) : (bySource[key] || 0) + bps
  }
  return formatSpeed(Object.values(bySource).reduce((sum, bps) => sum + bps, 0))
})
/** The Home grid: the picker's previews draw its real widgets, so it exposes their slots and sizes. */
const gridRef = ref(null)
/** The picker is open: its previews want status and downloads too. */
const pickerOpen = ref(false)
/** Categories without the looks that have no data source here; the map shows only what is on this screen. */
const pickerCategories = computed(() => looks.pickerCategories(replacedWidgets.value))
const visibleGrid = computed(() => gridLayout.value.filter((item) => !replacedWidgets.value.includes(item.id)))
/** Status is only fetched while a status look is on Home, or the picker is open; the synthetic entry keeps it running. */
const statusNeeded = computed(
  () => pickerOpen.value || gridLayout.value.some((item) => STATUS_LOOK_IDS.includes(item.id)),
)
const statusLayout = computed(() =>
  statusNeeded.value ? [...gridLayout.value, { id: 'server', x: 0, y: 0, w: 1, h: 1 }] : gridLayout.value,
)
const {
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
} = useHomeStatus({ snapshot, gridLayout: statusLayout, formatSpeed, apiRequest, readJson })
watch(statusNeeded, (on) => on && loadStatus())

/** This week's top ten films and series: fetched while a Top 10 look is on Home or the picker is open, every 10 minutes. */
const topList = ref({ movie: [], tv: [], ...(readHomeFeed('trending-top') || {}) })
const topNeeded = computed(
  () => pickerOpen.value || gridLayout.value.some((item) => TOP_LOOKS.includes(item.id)),
)
async function loadTopTen() {
  if (!topNeeded.value) return
  try {
    const response = await apiRequest('/api/homepage/trending/top', { signal: feedSignal() })
    const data = await readJson(response)
    if (response.ok && data) {
      topList.value = { movie: data.movie || [], tv: data.tv || [] }
      writeHomeFeed('trending-top', topList.value)
    }
  } catch (_) {
    /* the looks keep what they had */
  }
}
watch(topNeeded, (on) => on && loadTopTen())

// Later pages for the looks, one pager per feed type and source. Page 1 is the snapshot; the looks ask for more.
const arrNewLooks = useNewLooks(computed(() => arrFeed.value.new || []), 'arr')
const holyNewLooks = useNewLooks(computed(() => holyFeed.value.new || []), 'holy')
const arrRequestLooks = useRequestLooks(computed(() => arrFeed.value.asks || []), 'arr')
const holyRequestLooks = useRequestLooks(computed(() => holyFeed.value.asks || []), 'holy')
const arrUpcomingLooks = useUpcomingLooks(computed(() => arrFeed.value.soon || []), 'arr')
const holyUpcomingLooks = useUpcomingLooks(computed(() => holyFeed.value.soon || []), 'holy')

/** Inputs for the looks' adapters. Feeds are polled as before; the looks only read them, with their later pages added. */
const lookCtx = computed(() => ({
  holyOnly: holyOnly.value,
  arrFeed: { ...arrFeed.value, new: arrNewLooks.rows.value, asks: arrRequestLooks.rows.value, soon: arrUpcomingLooks.rows.value },
  holyFeed: { ...holyFeed.value, new: holyNewLooks.rows.value, asks: holyRequestLooks.rows.value, soon: holyUpcomingLooks.rows.value },
  holyUrl: holyApp.value?.url || '',
  // The same rows the Trending and Recently added rails show: admin filter applied, public URLs.
  recent: recentItems.value,
  trending: allTrendingItems.value,
  top: topList.value,
  snapshot: snapshot.value,
  playing: homeStatus.value.playing,
}))
// Which look draws which feed; the trending looks page through the Trending rails' pager.
const LOOK_FEED = {
  newCarousel: 'new',
  newBillboard: 'new',
  newPosters: 'new',
  newBanners: 'new',
  newSpotlight: 'new',
  trendMosaic: 'trending',
  trendSpotlight: 'trending',
  reqPipeline: 'requests',
  reqTiles: 'requests',
  calWeek: 'upcoming',
}
/** A look asked for more: fetch the next page of its feed (HolyArrs's or Sonarr/Radarr's, whichever Home shows). */
function moreFor(id) {
  const feed = LOOK_FEED[id]
  const holy = holyOnly.value
  if (feed === 'trending') return loadMoreTrendingLook()
  if (feed === 'new') return (holy ? holyNewLooks : arrNewLooks).more()
  if (feed === 'requests') return (holy ? holyRequestLooks : arrRequestLooks).more()
  if (feed === 'upcoming') return (holy ? holyUpcomingLooks : arrUpcomingLooks).more()
  return undefined
}
const looksNew = computed(() => looks.newItems(lookCtx.value))
const looksTrend = computed(() => looks.trendingItems(allTrendingItems.value))
const looksTopFilms = computed(() => looks.topItems(topList.value.movie))
const looksTopSeries = computed(() => looks.topItems(topList.value.tv))
const looksRequests = computed(() => looks.requestItems(lookCtx.value))
const looksCalendar = computed(() => looks.calendarItems(lookCtx.value))
const looksDownloads = computed(() => looks.downloadItems(snapshot.value.downloads))
const missingLogos = ref({})
// The picture behind the widget follows the stream that is swiped into view.
const playingSlide = ref(0)
const playingBackdrop = computed(() => {
  const rows = homeStatus.value.playing
  const row = rows[Math.min(playingSlide.value, rows.length - 1)]
  return row?.backdrop || row?.poster || ''
})
function onPlayingScroll(event) {
  const el = event.target
  if (el.clientWidth) playingSlide.value = Math.round(el.scrollLeft / el.clientWidth)
}
function nowPlayingFacts(row) {
  return [row.episode, row.episode_title, row.year, runtime(row.duration_seconds)]
    .filter(Boolean)
    .join(' · ')
}
const looksPlaying = computed(() => looks.playingItems(homeStatus.value.playing))
/** Items for each look that reads them. */
const LOOK_ITEMS = {
  newCarousel: looksNew,
  newBillboard: looksNew,
  newPosters: looksNew,
  newBanners: looksNew,
  newSpotlight: looksNew,
  trendTop: looksTopFilms,
  trendTopTv: looksTopSeries,
  trendMosaic: looksTrend,
  trendSpotlight: looksTrend,
  reqPipeline: looksRequests,
  reqTiles: looksRequests,
  calWeek: looksCalendar,
  calNext: looksCalendar,
  dlPosters: looksDownloads,
  dlSpeed: looksDownloads,
  playBackdrop: looksPlaying,
}
function itemsOf(id) {
  return LOOK_ITEMS[id]?.value ?? []
}
const newLookContent = computed(() =>
  Object.fromEntries(NEW_LOOK_IDS.map((id) => [id, looks.lookHasContent(id, lookCtx.value)])),
)
/** Status for the system looks: nothing until the first status call lands, so no fake numbers. */
const statusData = computed(() => (statusLoaded.value ? homeStatus.value : null))

/** Looks open the item's library page, or the trending detail when Seerr gave a title but no library link. */
function openLookItem(item, event) {
  if (!item?.url) return
  openApp(event, item.app || 'jellyfin', item.url)
}
/** Top 10: in the library opens the media server; a title Seerr can still get opens the request; otherwise its detail. */
function openTopItem(item, event) {
  const row = item?.raw || {}
  if (row.play_url) return openApp(event, row.play_app || 'jellyfin', row.play_url)
  if (row.can_request) return requestTitle(row)
  if (row.mediaId) return openTrending(row)
}
function openTrendingLook(item, event) {
  if (item?.topList) return openTopItem(item, event)
  if (item?.raw?.mediaId) return openTrending(item.raw)
  openLookItem(item, event)
}

const widgetNotes = computed(() => snapshot.value.widgets || [])
const CATEGORY_LABELS = {
  media: 'Media',
  requests: 'Requests',
  automation: 'Automation',
  indexers: 'Indexers',
  downloading: 'Downloading',
  subtitles: 'Subtitles',
  optimization: 'Optimization',
  maintenance: 'Maintenance',
}
const CATEGORY_ORDER = Object.keys(CATEGORY_LABELS)

const launcherGroups = computed(() => {
  const groups = new Map()
  for (const app of snapshot.value.apps || []) {
    const job = installJobs.value[app.name]
    const busy = !app.sick && job && BUSY_JOBS.includes(job.status)
    const id = app.category || 'other'
    if (!groups.has(id)) {
      groups.set(id, {
        id,
        label: t(CATEGORY_LABELS[id] || id),
        apps: [],
      })
    }
    groups.get(id).apps.push({
      ...app,
      ...(['failed', 'rollback_failed'].includes(job?.status)
        ? {
            state: 'unhealthy',
            state_label: t(job.status === 'rollback_failed' ? 'Recovery incomplete' : 'Setup failed'),
            sick: true,
          }
        : {}),
      ...(busy
        ? {
            state: job.status,
            state_label: t(
              {
                queued: 'Queued',
                installing: 'Installing',
                configuring: 'Configuring',
                updating: 'Updating',
              }[job.status],
            ),
          }
        : {}),
      progress_message:
        job && !busy && !['failed', 'rollback_failed'].includes(job.status)
          ? ''
          : (job?.message ?? app.progress_message),
      progress_updated_at: job?.updated_at ?? app.progress_updated_at,
      url: publicAppUrl(app.name, app.port, app.url || ''),
    })
  }
  return [...groups.values()].sort((a, b) => {
    const ai = CATEGORY_ORDER.indexOf(a.id)
    const bi = CATEGORY_ORDER.indexOf(b.id)
    return (ai === -1 ? 99 : ai) - (bi === -1 ? 99 : bi)
  })
})
// The dock shows every app in group order; anything busy or unhealthy gets a line under it.
const dockApps = computed(() => launcherGroups.value.flatMap((group) => group.apps))
const dockNotes = computed(() =>
  dockApps.value
    .filter((app) => app.sick || BUSY_JOBS.includes(app.state))
    .map((app) =>
      [`${app.display_name}: ${app.state_label || app.state}`, app.progress_message]
        .filter(Boolean)
        .join(' — '),
    ),
)

const seerrHomeUrl = computed(() => {
  const seerr = snapshot.value.seerr || {}
  const port = Number((snapshot.value.apps || []).find((app) => app.name === 'seerr')?.port || 5055)
  return publicAppUrl('seerr', port, seerr.url || '')
})

function mediaTypeMatches(item, filter) {
  if (!filter || filter === 'all') return true
  const kind = String(item?.mediaType || '').toLowerCase()
  if (filter === 'movie') return kind === 'movie'
  if (filter === 'tv') return kind === 'tv' || kind === 'series'
  return true
}

function requestStatusDot(item) {
  const status = String(item?.status || 'missing')
  if (status === 'available') return { cls: 'is-available', label: t('Available') }
  if (status === 'partial') return { cls: 'is-partial', label: t('Partially available') }
  if (item.requestStatus === 2) return { cls: 'is-requested', label: t('Approved') }
  if (status === 'requested' || status === 'monitored') return { cls: 'is-requested', label: t('Requested') }
  return { cls: 'is-missing', label: t('Not available') }
}

function trendingStatusDot(item) {
  const status = String(item?.status || '')
  if (status === 'deleted') return { cls: 'is-deleted', label: t('Deleted') }
  if (!['available', 'requested', 'monitored'].includes(status)) return null
  return requestStatusDot(item)
}

function notesFor(widget) {
  return widgetNotes.value.filter((item) => item.widget === widget)
}

const SOURCE_NAMES = {
  jellyfin: 'Jellyfin',
  plex: 'Plex',
  seerr: 'Seerr',
  sonarr: 'Sonarr',
  radarr: 'Radarr',
}

/** Still loading: first load, a cold server cache, or a source that has not answered yet. */
function isPending(widget) {
  return widgetsPending.value || (!snapshotError.value && (snapshot.value.waiting || []).includes(widget))
}

function waitingLabel(widget) {
  if (!(snapshot.value.waiting || []).includes(widget)) return ''
  const names = [
    ...new Set(
      notesFor(widget)
        .filter((note) => note.state === 'error')
        .map((note) => SOURCE_NAMES[note.source] || note.source),
    ),
  ]
  return names.length ? t('Waiting for {names}…', { names: names.join(t(' and ')) }) : ''
}

function debugFlagFromRoute() {
  const raw = route.query.debug
  return raw === '1' || raw === 'true'
}

async function loadSnapshot(force = false) {
  try {
    const res = await apiRequest(
      force ? '/api/homepage?include_calendar=false&refresh=1' : '/api/homepage?include_calendar=false',
      { signal: feedSignal() },
    )
    if (res.ok) {
      const data = await readJson(res)
      snapshot.value = {
        ...emptySnapshot(),
        ...data,
        calendar: data.calendar || [],
        downloads: downloadsFresh.value ? snapshot.value.downloads : data.downloads || [],
        recent: data.recent || [],
        requests: data.requests || [],
        trending: data.trending || [],
        widgets: mergeWidgetNotes(data.widgets || []),
        seerr: data.seerr || { available: false, url: null },
        waiting: data.waiting || [],
      }
      writeHomeFeed('snapshot', snapshot.value)
      if (data.partial || data.stale || (data.waiting || []).length) {
        // Ask again soon instead of waiting for the 20-second poll.
        const delay = partialRetryDelay(partialAttempts++)
        if (delay !== null && !partialTimer) {
          partialTimer = setTimeout(() => {
            partialTimer = null
            return loadSnapshot()
          }, delay)
        }
      } else {
        partialAttempts = 0
      }
      snapshotError.value = ''
    } else {
      snapshotError.value = t('Home API HTTP {status}', { status: res.status })
    }
  } catch (err) {
    snapshotError.value = err?.message || t('Home snapshot failed')
  } finally {
    loading.value = false
  }
  if (force) await loadDownloads()
}

const calendarRefresh = ref(0)

/** Pull to refresh: skip the server's cache and reload every widget now. */
function refreshHome() {
  calendarRefresh.value++
  return Promise.all([loadSnapshot(true), loadStatus(), loadOther()])
}

async function loadInstallJobs() {
  progressNow.value = Date.now() / 1000
  try {
    const res = await apiRequest('/api/catalog/install-jobs')
    if (!res.ok) return
    const data = await readJson(res)
    const jobs = data.jobs || []
    const finished = jobs.some(
      (job) =>
        !BUSY_JOBS.includes(job.status) &&
        installJobs.value[job.name]?.status !== job.status &&
        (BUSY_JOBS.includes(installJobs.value[job.name]?.status) ||
          snapshot.value.apps.some((app) => app.name === job.name && BUSY_JOBS.includes(app.state))),
    )
    installJobs.value = Object.fromEntries(jobs.map((job) => [job.name, job]))
    if (finished) loadSnapshot(true)
  } catch (_) {
    /* keep last progress and let its age show that it is stale */
  }
}

function mergeWidgetNotes(incoming) {
  if (!downloadsFresh.value) return incoming
  return [
    ...incoming.filter((note) => note.widget !== 'downloads'),
    ...(snapshot.value.widgets || []).filter((note) => note.widget === 'downloads'),
  ]
}

function formatSpeed(bps) {
  const n = Number(bps)
  if (!Number.isFinite(n) || n <= 0) return ''
  if (n >= 1000000) return `${(n / 1000000).toFixed(n >= 10000000 ? 0 : 1)} MB/s`
  if (n >= 1000) return `${Math.round(n / 1000)} KB/s`
  return `${Math.round(n)} B/s`
}

const {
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
} = useHomeSearch({ snapshot, shownLayout, activeBp, trendingMore, loadSnapshot, apiRequest, readJson })
watch(
  holyOnly,
  (only) => {
    if (only) searchProvider.value = 'prowlarr'
  },
  { immediate: true },
)

/** Move focus into a Home dialog when it opens and back to what opened it when it closes. */
function focusDialog(source, selector) {
  let opener = null
  watch(
    () => !!source.value,
    (open) => {
      if (open) {
        opener = document.activeElement
        const dialog = document.querySelector(selector)
        ;(dialog?.querySelector('button:not([disabled]), input:not([disabled]), a[href]') || dialog)?.focus()
      } else {
        if (opener?.isConnected) opener.focus()
        opener = null
      }
    },
    { flush: 'post' },
  )
}
focusDialog(trendingDetail, '.home-title-dialog')
focusDialog(trailerPlayer, '.home-trailer-dialog')
focusDialog(requestChoice, '.home-request-dialog')

const STATUS_LABELS = {
  available: 'Available',
  partial: 'Partly available',
  requested: 'Requested',
  monitored: 'In library, not downloaded yet',
  missing: 'Not in library',
}

function statusLabel(item) {
  const label = STATUS_LABELS[item?.status]
  return label ? t(label) : ''
}

// Download client states (qBittorrent, SABnzbd) as words a person reads.
const DOWNLOAD_STATUS = {
  downloading: 'Downloading',
  metadl: 'Downloading',
  stalleddl: 'Stalled',
  stalled: 'Stalled',
  pauseddl: 'Paused',
  paused: 'Paused',
  queueddl: 'Queued',
  queued: 'Queued',
}
function downloadStatus(status) {
  const key = DOWNLOAD_STATUS[String(status ?? '').toLowerCase()]
  return key ? t(key) : String(status ?? '')
}

// Phones start on today; larger screens choose week or list from the card width.
const calendarPhone = computed(() => activeBp.value === 'phone')
const calendarWide = computed(() => {
  const item = gridLayout.value.find((entry) => entry.id === 'calendar')
  return !!item && activeBp.value !== 'phone' && item.w * 12 >= 7 * BREAKPOINTS[activeBp.value].cols
})
// A smaller screen's preview that no longer fits the window gives way to the window's own layout.
watch(viewportBp, () => {
  if (previewBp.value && !previewOptions.value.includes(previewBp.value)) previewBp.value = ''
})
watch(editing, (on) => {
  if (on) return
  previewBp.value = ''
  sheet.value = null
  pickerOpen.value = false
  toast.value = null
})

function launcherTitle(app) {
  if (app.state_label) return `${app.display_name}: ${app.state_label}`
  return app.display_name
}

function launcherOpen(app) {
  return app.state === 'running'
}

const vpnNotice = computed(() => {
  const vpn = snapshot.value.vpn
  if (!vpn?.enabled || vpn.tunnel_up || !vpn.waiting?.length) return ''
  const names = vpn.waiting.map(
    (name) => (snapshot.value.apps || []).find((app) => app.name === name)?.display_name || name,
  )
  const error = vpn.last_error ? ` ${t('Last VPN error: {message}', { message: vpn.last_error })}` : ''
  return (
    t('VPN is on but not connected yet. {names} will remain stopped until it connects.', {
      names: names.join(', '),
    }) + error
  )
})

const MEDIA_LABELS = { tv: 'Series', movie: 'Movie' }

// Requests, trending and recent carry mediaType; calendar entries only kind and source.
function mediaKind(item) {
  const kind = String(item?.mediaType || item?.kind || item?.source || '').toLowerCase()
  if (['tv', 'series', 'episode', 'season', 'sonarr'].includes(kind)) return 'tv'
  if (['movie', 'radarr'].includes(kind)) return 'movie'
  return ''
}

function onWidgetDebugEvent(event) {
  if (debugFlagFromRoute()) {
    widgetDebug.value = true
    return
  }
  if (event?.detail && typeof event.detail.enabled === 'boolean') {
    widgetDebug.value = event.detail.enabled
    return
  }
  widgetDebug.value = readHomepageWidgetDebug()
}

onMounted(() => {
  loadTrendingFilter()
  try {
    const params = new URLSearchParams(window.location.search)
    widgetDebug.value = debugFlagFromRoute() || params.get('debug') === '1' || readHomepageWidgetDebug()
  } catch (_) {
    widgetDebug.value = debugFlagFromRoute() || readHomepageWidgetDebug()
  }
  window.addEventListener(HOMEPAGE_WIDGET_DEBUG_EVENT, onWidgetDebugEvent)
  window.addEventListener('keydown', onArrangeKey)
  document.addEventListener('pointerdown', onSearchPointerDown)
  loadSnapshot()
  // Cached feeds already name the apps, so these start with the snapshot instead of after it.
  loadHolyarrs()
  loadArrs()
  loadTopTen()
  // Defer live queues so first paint is the launcher snapshot.
  setTimeout(() => loadDownloads(), 750)
  poll = startGuardedInterval(loadSnapshot, 20000)
  downloadsPoll = startGuardedInterval(loadDownloads, 8000)
  installPoll = startGuardedInterval(loadInstallJobs, 3000, { immediate: true })
  statusPoll = startGuardedInterval(loadStatus, 10000, { immediate: true })
  topPoll = startGuardedInterval(loadTopTen, 600000)
  // History changes slowly, and NZBGet sends all of it.
  otherPoll = startGuardedInterval(loadOther, 60000, { immediate: true })
  holyPoll = startGuardedInterval(loadHolyarrs, 60000, { immediate: true })
  arrPoll = startGuardedInterval(loadArrs, 60000, { immediate: true })
})
watch(
  () => route.query.debug,
  (value) => {
    if (value === '1' || value === 'true') widgetDebug.value = true
    if (value === undefined && route.name === 'home') {
      widgetDebug.value = readHomepageWidgetDebug()
    }
  },
)
onUnmounted(() => {
  homeEditing.value = false
  clearDockMagnification()
  dockObserver?.disconnect()
  window.removeEventListener(HOMEPAGE_WIDGET_DEBUG_EVENT, onWidgetDebugEvent)
  window.removeEventListener('keydown', onArrangeKey)
  document.removeEventListener('pointerdown', onSearchPointerDown)
  clearTimeout(toastTimer)
  if (poll) poll()
  if (downloadsPoll) downloadsPoll()
  if (installPoll) installPoll()
  if (statusPoll) statusPoll()
  if (topPoll) topPoll()
  if (otherPoll) otherPoll()
  if (holyPoll) holyPoll()
  if (arrPoll) arrPoll()
  if (partialTimer) clearTimeout(partialTimer)
  closeSearch()
})
</script>

<template>
  <section
    class="home-shell"
    :class="{ 'has-floating-dock': !loading && snapshot.apps.length && !dockHidden, 'is-arranging': editing }"
    :style="{ '--home-dock-height': `${dockHeight}px` }"
  >
    <PullToRefresh :refresh="refreshHome" :disabled="loading || editing" />
    <div v-if="loading" class="home-skeleton" role="status" :aria-label="$t('Loading Home')">
      <div class="home-dock glass-pill" aria-hidden="true">
        <div class="home-dock-row">
          <span v-for="n in 8" :key="n" class="home-skel home-skel-icon"></span>
        </div>
      </div>
      <article class="home-widget glass-card" aria-hidden="true">
        <span class="home-skel home-skel-label"></span>
        <div class="home-rail">
          <span v-for="n in 6" :key="n" class="home-skel home-skel-poster"></span>
        </div>
      </article>
    </div>
    <p v-if="snapshotError" class="home-notice" role="alert">{{ snapshotError }}</p>
    <p v-if="vpnNotice" class="home-notice" role="status">
      {{ vpnNotice }}
      <a href="#/settings/vpn" class="home-notice-link">{{ $t('Open Settings → VPN') }}</a>
    </p>

    <div v-if="!loading && !snapshot.apps.length" class="home-empty glass-card">
      <h3>{{ $t('Nothing to launch yet') }}</h3>
      <p>
        {{
          $t(
            'Finish setup or install apps from Catalog. This page only lists installed applications with a WebUI.',
          )
        }}
      </p>
      <button type="button" class="ui-btn ui-btn-primary" @click="emit('manage')">
        {{ $t('Go to Catalog') }}
      </button>
    </div>

    <template v-else-if="!loading">
      <Teleport to=".app-container" defer>
        <nav v-if="!dockHidden" ref="dockElement" class="home-dock is-floating" :aria-label="$t('Apps')">
          <span class="home-dock-base glass-pill" aria-hidden="true"></span>
          <div
            class="home-dock-row"
            @pointermove.passive="magnifyDock"
            @pointerleave="releaseDock"
            @pointercancel="releaseDock"
            @scroll.passive="onDockScroll"
          >
            <component
              :is="launcherOpen(app) ? 'a' : 'span'"
              v-for="app in dockApps"
              :key="app.name"
              class="home-app"
              :class="{
                'is-down': app.state !== 'running' && !app.sick,
                'is-sick': app.sick,
                'is-busy': BUSY_JOBS.includes(app.state),
              }"
              v-bind="
                launcherOpen(app)
                  ? { href: app.url, target: '_blank', rel: 'noopener noreferrer' }
                  : { role: 'img' }
              "
              :title="launcherTitle(app)"
              :aria-label="launcherTitle(app)"
              @click="launcherOpen(app) && openApp($event, app.name, app.url)"
            >
              <span class="home-app-tile" aria-hidden="true">
                <img v-if="appIconSrc(app.name)" :src="appIconSrc(app.name)" alt="" class="home-app-icon" />
                <span v-else class="home-app-fallback">{{ app.display_name.slice(0, 1) }}</span>
              </span>
            </component>
          </div>
          <p v-if="dockNotes.length" class="home-dock-notes" aria-live="polite">
            {{ dockNotes.join(' · ') }}
          </p>
        </nav>
      </Teleport>

      <div
        class="home-grid-wrap"
        :class="{ 'is-preview': previewing }"
        :style="previewing ? { maxWidth: `${BREAKPOINTS[activeBp].preview}px` } : null"
      >
        <HomeGrid
          ref="gridRef"
          :layout="shownLayout"
          :bp="activeBp"
          :editing="editing"
          :highlight="highlight"
          :raise="searchOpen && !editing ? 'searchbar' : ''"
          :bottom-inset="(dockHidden ? 0 : dockHeight) + (editing ? 96 : 24)"
          @change="onGridChange"
          @remove="removeWidget"
          @open="openWidget"
        >
          <template #greeting>
            <HomeGreeting :name="firstName.trim() || username" :summary="heroSummary" />
          </template>

          <template #holyarrs>
            <HolyarrsWidget
              v-if="holyApp"
              :url="holyApp.url"
              @open="openApp($event, 'holyarrs', holyApp.url)"
              @removed="loadSnapshot(true)"
            />
          </template>

          <template v-for="kind in ['new', 'soon', 'asks']" #[`holy${kind}`] :key="kind">
            <HolyarrsFeed
              v-if="holyApp"
              :kind="kind"
              :feed="holyFeed"
              holy
              :url="holyApp.url"
              @open="(event, link, app) => openApp(event, app || 'holyarrs', link)"
            />
          </template>

          <template v-for="[id, kind] in [['arrnew', 'new'], ['arrsoon', 'soon'], ['arrasks', 'asks'], ['arrbusy', 'busy'], ['arrbrief', 'brief']]" #[id] :key="id">
            <HolyarrsFeed
              :kind="kind"
              :feed="arrFeed"
              url=""
              :pending="pendingRequests"
              @review="openRequestReview"
              @open="(event, link, app) => openApp(event, app, link)"
            />
          </template>

          <template #arrtrending>
            <ArrTrending
              :items="trendingItems"
              :filter="trendingFilter"
              :busy="trendingFilterBusy"
              :error="trendingFilterError"
              :pending="isPending('trending') && !snapshot.trending.length"
              :empty="
                snapshot.trending.length
                  ? $t(
                      trendingFilter === 'movie'
                        ? 'No movies in this filter.'
                        : trendingFilter === 'tv'
                          ? 'No series in this filter.'
                          : 'No titles in this filter.',
                    )
                  : $t(
                      snapshot.seerr?.available
                        ? 'No trending titles right now.'
                        : 'Trending titles appear when Seerr is running.',
                    )
              "
              :dot="trendingStatusDot"
              :label="statusLabel"
              :kind="mediaKind"
              @filter="setTrendingFilter"
              @open="openTrending"
              @more="loadMoreTrending"
              @rail="trendingRail = looks.liveEl(trendingRail, $event)"
            />
          </template>

          <template #arragenda>
            <ArrAgenda :feed="arrFeed" @open="(event, link, app) => openApp(event, app, link)" />
          </template>

          <template v-for="id in MEDIA_LOOKS" #[id] :key="id">
            <HomeLooksMedia :look="id" :items="itemsOf(id)" @open="openLookItem" @more="moreFor(id)" />
          </template>

          <template v-for="id in TREND_LOOKS" #[id] :key="id">
            <HomeLooksMedia :look="id" :items="itemsOf(id)" @open="openTrendingLook" @more="moreFor(id)" />
          </template>

          <template v-for="id in TOP_LOOKS" #[id] :key="id">
            <HomeLooksMedia :look="id" :items="itemsOf(id)" @open="openTopItem" />
          </template>

          <template v-for="id in PLANNED_LOOKS" #[id] :key="id">
            <HomeLooksPlanned :look="id" :items="itemsOf(id)" @open="openLookItem" @more="moreFor(id)" />
          </template>

          <template v-for="id in STATUS_LOOKS" #[id] :key="id">
            <HomeLooksStatus :look="id" :items="itemsOf(id)" :data="statusData" @open="openLookItem" />
          </template>

          <template v-for="id in SYSTEM_LOOKS" #[id] :key="id">
            <HomeLooksStatus :look="id" :data="statusData" />
          </template>

          <template #searchbar>
            <section :ref="(el) => (searchRoot = looks.liveEl(searchRoot, el))" class="home-search">
              <form class="home-search-pill glass-pill" role="search" @submit.prevent="runSearch">
                <label class="home-sr" for="home-search-provider">{{ $t('Search in') }}</label>
                <UiSelect
                  v-if="!holyOnly"
                  id="home-search-provider"
                  v-model="searchProvider"
                  class="home-search-provider"
                  variant="search"
                  :aria-label="$t('Search in')"
                  :options="[
                    { value: 'seerr', label: $t('Movies & Series'), short: $t('Media') },
                    { value: 'prowlarr', label: $t('Other') },
                  ]"
                  @change="onProviderChange"
                />
                <svg
                  class="home-search-mark"
                  width="20"
                  height="20"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  stroke-width="2"
                  stroke-linecap="round"
                  aria-hidden="true"
                >
                  <circle cx="11" cy="11" r="7" />
                  <path d="M20 20l-3.5-3.5" />
                </svg>
                <label class="home-sr" for="home-search">{{ $t('Search') }}</label>
                <input
                  id="home-search"
                  v-model="query"
                  class="home-search-input"
                  type="search"
                  enterkeyhint="search"
                  autocomplete="off"
                  :placeholder="searchPlaceholder"
                  @input="onQueryInput"
                  @keydown.esc="closeSearch"
                />
                <button
                  v-if="query.trim()"
                  type="button"
                  class="home-search-clear"
                  :aria-label="$t('Clear search')"
                  :title="$t('Clear search')"
                  @click="clearSearchQuery"
                >
                  <svg
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    stroke-width="2.4"
                    stroke-linecap="round"
                    aria-hidden="true"
                  >
                    <path d="M6 6l12 12M18 6L6 18" />
                  </svg>
                </button>
                <button
                  type="submit"
                  class="ui-btn ui-btn-primary home-search-btn"
                  :aria-label="$t('Search')"
                  :disabled="searching"
                >
                  <svg
                    class="home-search-go"
                    width="18"
                    height="18"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    stroke-width="2.4"
                    stroke-linecap="round"
                    aria-hidden="true"
                  >
                    <circle cx="11" cy="11" r="7" />
                    <path d="M20 20l-3.5-3.5" />
                  </svg>
                  <span>{{ $t('Search') }}</span>
                </button>
              </form>
              <div v-if="searchOpen" class="home-hero-results glass-popover" :class="searchAnchor">
                <div class="home-results-scroll">
                  <p v-if="notice" class="home-notice" role="status">{{ notice }}</p>
                  <p v-if="searchError" class="home-notice home-notice-error" role="alert">
                    {{ searchError }}
                  </p>
                  <p
                    v-else-if="searchProvider === 'seerr' && !snapshot.seerr.available && !notice"
                    class="home-muted"
                  >
                    {{ $t('Install and start Seerr to request titles from this page.') }}
                  </p>
                  <p v-if="searching" class="home-muted" role="status">{{ $t('Searching…') }}</p>
                  <p
                    v-else-if="searchedFor && !results.length && !searchError"
                    class="home-muted"
                    role="status"
                  >
                    {{ $t('No results for “{query}”.', { query: searchedFor }) }}
                  </p>
                  <ul v-if="results.length" class="home-results">
                    <li v-for="item in results" :key="resultKey(item)" class="home-result">
                      <img
                        v-if="item.poster"
                        :src="item.poster"
                        loading="lazy"
                        decoding="async"
                        alt=""
                        class="home-poster"
                      />
                      <div class="home-result-body">
                        <strong>{{ item.title }}</strong>
                        <span v-if="item.source === 'prowlarr'">{{ item.detail }}</span>
                        <span v-else
                          >{{ item.mediaType === 'tv' ? $t('TV') : 'Movie' }}
                          {{ String(item.year || '').slice(0, 4) }}</span
                        >
                        <span v-if="statusLabel(item)" class="home-status" :class="`is-${item.status}`">{{
                          statusLabel(item)
                        }}</span>
                      </div>
                      <button
                        v-if="item.can_request && (searchSeerr || item.source === 'prowlarr')"
                        type="button"
                        class="ui-btn ui-btn-primary"
                        :disabled="requestBusy === resultKey(item)"
                        @click="requestTitle(item)"
                      >
                        {{
                          requestBusy === resultKey(item)
                            ? item.source === 'prowlarr'
                              ? $t('Sending…')
                              : $t('Requesting…')
                            : item.source === 'prowlarr'
                              ? $t('Download')
                              : $t(item.mediaType === 'tv' ? 'Request seasons' : 'Request')
                        }}
                      </button>
                    </li>
                  </ul>
                </div>
              </div>
            </section>
          </template>

          <template #recent>
            <article class="home-card glass-card">
              <div class="home-rail-head">
                <h3>{{ $t('Recently added') }}</h3>
              </div>
              <div
                v-if="snapshot.recent.length"
                :ref="(el) => (recentRail = looks.liveEl(recentRail, el))"
                class="home-rail"
                tabindex="0"
                role="group"
                :aria-label="$t('Recently added')"
                @scroll.passive="loadMoreRecent"
              >
                <a
                  v-for="(item, idx) in recentItems"
                  :key="idx"
                  class="home-tile"
                  :href="item.url || undefined"
                  :target="item.url ? '_blank' : undefined"
                  rel="noopener noreferrer"
                  @click="item.url && openApp($event, item.source || 'jellyfin', item.url)"
                >
                  <span class="home-tile-art">
                    <HomePoster v-if="item.poster" :src="item.poster" class="home-tile-poster" />
                    <span v-else class="home-tile-fallback">{{ item.title.slice(0, 1) }}</span>
                    <span v-if="mediaKind(item)" class="media-badge">{{
                      $t(MEDIA_LABELS[mediaKind(item)])
                    }}</span>
                  </span>
                  <span class="home-tile-title" :title="item.title">{{ item.title }}</span>
                  <span v-if="item.detail" class="home-tile-meta" :title="recentDetail(item, true)">{{
                    recentDetail(item)
                  }}</span>
                </a>
              </div>
              <template v-else-if="isPending('recent')">
                <div class="home-rail" aria-hidden="true">
                  <span v-for="n in 6" :key="n" class="home-skel home-skel-poster"></span>
                </div>
                <p v-if="waitingLabel('recent')" class="home-muted">{{ waitingLabel('recent') }}</p>
              </template>
              <p v-else class="home-muted">{{ $t('Nothing recently added.') }}</p>
              <ul v-if="widgetDebug && notesFor('recent').length" class="home-debug">
                <li v-for="(note, idx) in notesFor('recent')" :key="idx">
                  <span class="home-debug-state" :data-state="note.state">{{ note.state }}</span>
                  <span>{{ note.source }} — {{ note.detail }}</span>
                </li>
              </ul>
            </article>
          </template>
          <template #requests>
            <article class="home-card glass-card">
              <div class="home-rail-head">
                <h3>{{ $t('Requests') }}</h3>
                <div class="home-rail-tools">
                  <div
                    v-if="snapshot.requests.length"
                    class="home-type-filter"
                    role="group"
                    :aria-label="$t('Filter requests')"
                  >
                    <button
                      type="button"
                      class="ui-btn ui-btn-ghost"
                      :class="{ 'is-active': requestsFilter === 'all' }"
                      :aria-pressed="requestsFilter === 'all'"
                      @click="requestsFilter = 'all'"
                    >
                      {{ $t('All') }}
                    </button>
                    <button
                      type="button"
                      class="ui-btn ui-btn-ghost"
                      :class="{ 'is-active': requestsFilter === 'movie' }"
                      :aria-pressed="requestsFilter === 'movie'"
                      @click="requestsFilter = 'movie'"
                    >
                      {{ $t('Movies') }}
                    </button>
                    <button
                      type="button"
                      class="ui-btn ui-btn-ghost"
                      :class="{ 'is-active': requestsFilter === 'tv' }"
                      :aria-pressed="requestsFilter === 'tv'"
                      @click="requestsFilter = 'tv'"
                    >
                      {{ $t('Series') }}
                    </button>
                  </div>
                  <UiSelect
                    v-if="snapshot.requests.length"
                    v-model="requestAvailability"
                    variant="inline"
                    :aria-label="$t('Filter request availability')"
                    :options="[
                      { value: 'all', label: $t('All statuses') },
                      { value: 'waiting', label: $t('Approved, awaiting availability') },
                    ]"
                  />
                </div>
              </div>
              <p
                v-if="reviewNotice && !shownLayout.some((item) => item.id === 'approvals')"
                class="home-muted"
                role="status"
              >
                {{ reviewNotice }}
              </p>
              <div
                v-if="requestItems.length"
                :ref="(el) => (requestsRail = looks.liveEl(requestsRail, el))"
                class="home-rail home-requests-rail"
                tabindex="0"
                role="group"
                :aria-label="$t('Requests')"
                @scroll.passive="scrollRequests"
              >
                <component
                  :is="item.requestStatus === 1 && item.requestId ? 'button' : 'a'"
                  v-for="(item, idx) in requestsWindowItems"
                  :key="
                    item.requestId ||
                    `${requestsWindowStart + idx}-${item.mediaType}-${item.mediaId || item.title}`
                  "
                  class="home-tile home-request-tile"
                  :type="item.requestStatus === 1 && item.requestId ? 'button' : undefined"
                  :href="
                    item.requestStatus === 1 && item.requestId
                      ? undefined
                      : item.url || seerrHomeUrl || undefined
                  "
                  :target="item.requestStatus === 1 && item.requestId ? undefined : '_blank'"
                  rel="noopener noreferrer"
                  @click="
                    item.requestStatus === 1 && item.requestId
                      ? openRequestReview(item)
                      : (item.url || seerrHomeUrl) && openApp($event, 'seerr', item.url || seerrHomeUrl)
                  "
                >
                  <span class="home-tile-art">
                    <HomePoster v-if="item.poster" :src="item.poster" class="home-tile-poster" />
                    <span v-else class="home-tile-fallback">{{ item.title.slice(0, 1) }}</span>
                    <span v-if="mediaKind(item)" class="media-badge">{{
                      $t(MEDIA_LABELS[mediaKind(item)])
                    }}</span>
                  </span>
                  <span class="home-tile-title" :title="item.title">{{ item.title }}</span>
                  <span class="home-tile-meta home-req-status" :class="requestStatusDot(item).cls">
                    {{
                      item.requestStatus === 1 && item.requestId
                        ? $t('Review request')
                        : item.requestStatus === 3
                          ? $t('Declined')
                          : requestStatusDot(item).label
                    }}
                  </span>
                </component>
              </div>
              <template v-else-if="isPending('requests')">
                <div class="home-rail" aria-hidden="true">
                  <span v-for="n in 6" :key="n" class="home-skel home-skel-poster"></span>
                </div>
                <p v-if="waitingLabel('requests')" class="home-muted">{{ waitingLabel('requests') }}</p>
              </template>
              <p v-else-if="snapshot.requests.length" class="home-muted">
                {{
                  requestsFilter === 'movie'
                    ? $t('No movie requests in this filter.')
                    : requestsFilter === 'tv'
                      ? $t('No series requests in this filter.')
                      : $t('No requests in this filter.')
                }}
              </p>
              <p v-else class="home-muted">
                {{ $t('No Seerr requests yet. Search above to request a title.') }}
              </p>
              <ul v-if="widgetDebug && notesFor('requests').length" class="home-debug">
                <li v-for="(note, idx) in notesFor('requests')" :key="idx">
                  <span class="home-debug-state" :data-state="note.state">{{ note.state }}</span>
                  <span>{{ note.source }} — {{ note.detail }}</span>
                </li>
              </ul>
            </article>
          </template>
          <template #approvals>
            <article class="home-card glass-card" role="region" :aria-label="$t('Pending requests')">
              <h3>{{ $t('Pending requests') }}</h3>
              <p v-if="reviewNotice" class="home-muted" role="status">{{ reviewNotice }}</p>
              <ul v-if="pendingRequests.length" class="home-approval-list">
                <li v-for="item in pendingRequests" :key="item.requestId">
                  <div>
                    <strong>{{ item.title }}</strong>
                    <div v-if="item.detail" class="home-muted">
                      {{ $t('Requested by {name}', { name: item.detail }) }}
                    </div>
                  </div>
                  <button
                    type="button"
                    class="ui-btn ui-btn-ghost"
                    :aria-label="$t('Review request') + ' · ' + item.title"
                    @click="openRequestReview(item)"
                  >
                    {{ $t('Review request') }}
                  </button>
                </li>
              </ul>
              <p v-else-if="isPending('requests')" class="home-muted" role="status">
                {{ $t('Loading requests…') }}
              </p>
              <p v-else class="home-muted">{{ $t('No pending requests.') }}</p>
            </article>
          </template>
          <template #trending>
            <article class="home-card glass-card home-card-trending">
              <div class="home-rail-head home-trending-head">
                <h3>{{ $t('Trending') }}</h3>
                <div class="home-rail-tools home-trending-tools">
                  <div
                    v-if="snapshot.trending.length"
                    class="home-type-filter"
                    role="group"
                    :aria-label="$t('Filter trending')"
                  >
                    <button
                      type="button"
                      class="ui-btn ui-btn-ghost"
                      :class="{ 'is-active': trendingFilter === 'all' }"
                      :disabled="trendingFilterBusy"
                      :aria-pressed="trendingFilter === 'all'"
                      @click="setTrendingFilter('all')"
                    >
                      {{ $t('All') }}
                    </button>
                    <button
                      type="button"
                      class="ui-btn ui-btn-ghost"
                      :class="{ 'is-active': trendingFilter === 'movie' }"
                      :disabled="trendingFilterBusy"
                      :aria-pressed="trendingFilter === 'movie'"
                      @click="setTrendingFilter('movie')"
                    >
                      {{ $t('Movies') }}
                    </button>
                    <button
                      type="button"
                      class="ui-btn ui-btn-ghost"
                      :class="{ 'is-active': trendingFilter === 'tv' }"
                      :disabled="trendingFilterBusy"
                      :aria-pressed="trendingFilter === 'tv'"
                      @click="setTrendingFilter('tv')"
                    >
                      {{ $t('Series') }}
                    </button>
                  </div>
                  <p v-if="trendingFilterError" role="alert">{{ trendingFilterError }}</p>
                </div>
              </div>
              <div
                v-if="trendingItems.length"
                :ref="(el) => (trendingRail = looks.liveEl(trendingRail, el))"
                class="home-rail"
                tabindex="0"
                role="group"
                :aria-label="$t('Trending')"
                @scroll.passive="loadMoreTrending"
              >
                <div v-for="(item, idx) in trendingItems" :key="idx" class="home-tile home-tile-trending">
                  <button
                    type="button"
                    class="home-tile-link"
                    :aria-haspopup="item.mediaId ? 'dialog' : undefined"
                    @click="openTrending(item)"
                  >
                    <span class="home-tile-art">
                      <HomePoster v-if="item.poster" :src="item.poster" class="home-tile-poster" />
                      <span v-else class="home-tile-fallback">{{ item.title.slice(0, 1) }}</span>
                      <span
                        v-if="trendingStatusDot(item)"
                        class="home-status-dot"
                        :class="trendingStatusDot(item).cls"
                        :title="trendingStatusDot(item).label"
                        role="img"
                        :aria-label="trendingStatusDot(item).label"
                      ></span>
                      <span v-if="mediaKind(item)" class="media-badge">{{
                        $t(MEDIA_LABELS[mediaKind(item)])
                      }}</span>
                    </span>
                    <span class="home-tile-title" :title="item.title">{{ item.title }}</span>
                    <span v-if="item.status !== 'missing' && statusLabel(item)" class="home-tile-meta">{{
                      statusLabel(item)
                    }}</span>
                  </button>
                </div>
              </div>
              <template v-else-if="isPending('trending')">
                <div class="home-rail" aria-hidden="true">
                  <span v-for="n in 6" :key="n" class="home-skel home-skel-poster"></span>
                </div>
                <p v-if="waitingLabel('trending')" class="home-muted">{{ waitingLabel('trending') }}</p>
              </template>
              <p v-else-if="snapshot.trending.length" class="home-muted">
                {{
                  trendingFilter === 'movie'
                    ? $t('No movies in this filter.')
                    : trendingFilter === 'tv'
                      ? $t('No series in this filter.')
                      : $t('No titles in this filter.')
                }}
              </p>
              <p v-else class="home-muted">
                {{
                  $t(
                    snapshot.seerr?.available
                      ? 'No trending titles right now.'
                      : 'Trending titles appear when Seerr is running.',
                  )
                }}
              </p>
              <ul v-if="widgetDebug && notesFor('trending').length" class="home-debug">
                <li v-for="(note, idx) in notesFor('trending')" :key="idx">
                  <span class="home-debug-state" :data-state="note.state">{{ note.state }}</span>
                  <span>{{ note.source }} — {{ note.detail }}</span>
                </li>
              </ul>
            </article>
          </template>
          <template #calendar>
            <CalendarFeed
              :refresh-key="calendarRefresh"
              :wide="calendarWide"
              :phone="calendarPhone"
              v-slot="{ notes }"
            >
              <ul v-if="widgetDebug && notes.length" class="home-debug">
                <li v-for="(note, idx) in notes" :key="idx">
                  <span class="home-debug-state" :data-state="note.state">{{ note.state }}</span>
                  <span>{{ note.source }} — {{ note.detail }}</span>
                </li>
              </ul>
            </CalendarFeed>
          </template>
          <template #downloads>
            <article class="home-card glass-card home-card-downloads">
              <div class="home-widget-head">
                <h3>{{ $t('Downloading') }}</h3>
                <span
                  v-if="downloadFilter === 'all' && movingDownloads.length && !downloadPause.paused"
                  class="home-card-stat"
                  >{{ movingDownloads.length
                  }}<template v-if="totalSpeed"> · {{ totalSpeed }}</template></span
                >
                <UiSelect
                  v-if="snapshot.downloads.length"
                  v-model="downloadFilter"
                  variant="inline"
                  :aria-label="$t('Filter downloads')"
                  :options="[
                    { value: 'all', label: $t('All downloads') },
                    { value: 'problems', label: $t('Problems') },
                  ]"
                />
                <UiSelect
                  v-if="(downloadFilter === 'problems' ? problemDownloads : movingDownloads).length > 1"
                  v-model="downloadSort"
                  class="home-sort"
                  variant="inline"
                  :aria-label="$t('Sort downloads')"
                  :options="[
                    { value: 'queue', label: $t('Queue order') },
                    { value: 'desc', label: $t('Most done first') },
                    { value: 'asc', label: $t('Least done first') },
                  ]"
                />
                <div v-if="downloadPause.paused" class="home-pause is-paused">
                  <span class="home-muted">{{ pausedLabel }}</span>
                  <button
                    type="button"
                    class="ui-btn ui-btn-ghost"
                    :disabled="pauseBusy"
                    @click="setDownloadsPaused(false)"
                  >
                    {{ $t('Resume all') }}
                  </button>
                </div>
                <div v-else-if="snapshot.downloads.length" class="home-pause">
                  <!-- One menu instead of a duration select beside a pause button: picking a duration pauses. -->
                  <UiSelect
                    :model-value="pauseFor"
                    variant="inline"
                    :disabled="pauseBusy"
                    :placeholder="$t('Pause for')"
                    :aria-label="$t('Pause all downloads')"
                    :options="[
                      { value: '30', label: $t('30 min') },
                      { value: '60', label: $t('1 hour') },
                      { value: '180', label: $t('3 hours') },
                      { value: 'until', label: $t('Until I resume') },
                    ]"
                    @change="pauseDownloadsFor"
                  />
                </div>
              </div>
              <div
                v-if="downloadFilter === 'all' && movingDownloads.length && !downloadPause.paused"
                class="home-dl-compact"
              >
                <span class="home-dl-count"
                  >{{ movingDownloads.length }}<small>{{ $t('active') }}</small></span
                >
                <span class="home-muted home-dl-meta">{{ totalSpeed || $t('Waiting for speed') }}</span>
                <span class="home-bar"><span :style="{ width: `${downloadsProgress}%` }" /></span>
              </div>
              <div class="home-card-body">
                <details
                  v-if="stuckItems.length"
                  class="home-stuck"
                  :open="downloadFilter === 'problems' || problemDownloads.length > 0"
                >
                  <summary class="home-muted">{{ $t('Not moving:') }} {{ stuckSummary }}</summary>
                  <div class="home-stuck-head">
                    <span class="home-muted">{{
                      $t('Removing blocklists the release; Sonarr and Radarr search for another.')
                    }}</span>
                    <button
                      type="button"
                      class="ui-btn ui-btn-ghost"
                      :disabled="removeBusy.size > 0"
                      @click="removeDownloads(stuckItems, true)"
                    >
                      {{ $t('Remove all') }}
                    </button>
                  </div>
                  <ul>
                    <li
                      v-for="item in stuckItems"
                      :key="item.download_id || item.title"
                      class="home-stuck-item"
                    >
                      <span class="home-stuck-title">
                        {{ cleanReleaseTitle(item.title) }}
                        <small class="home-muted"
                          >{{ item.source }} · {{ downloadStatus(item.status) }} · {{ item.progress }}%</small
                        >
                      </span>
                      <button
                        type="button"
                        class="home-stuck-remove"
                        :aria-label="$t('Remove {name}', { name: item.title })"
                        :title="$t('Remove {name}', { name: item.title })"
                        :disabled="!item.download_id || removeBusy.has(item.download_id)"
                        @click="removeDownloads([item])"
                      >
                        <svg
                          viewBox="0 0 24 24"
                          fill="none"
                          stroke="currentColor"
                          stroke-width="2"
                          stroke-linecap="round"
                          stroke-linejoin="round"
                          aria-hidden="true"
                        >
                          <path
                            d="M3 6h18M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6M10 11v6M14 11v6"
                          />
                        </svg>
                      </button>
                    </li>
                  </ul>
                </details>
                <ul v-if="downloadFilter === 'all' && movingDownloads.length">
                  <li v-for="(item, idx) in movingDownloads" :key="idx">
                    <span class="home-dl-row">
                      <strong :title="item.title">{{ cleanReleaseTitle(item.title) }}</strong>
                      <span class="home-dl-pct font-mono">{{ item.progress }}%</span>
                    </span>
                    <span class="home-bar"><span :style="{ width: `${item.progress}%` }" /></span>
                    <span class="home-muted home-dl-meta">
                      {{ item.source }} · {{ downloadStatus(item.status) }}
                      <span v-if="formatSpeed(item.speed_bps)" class="home-speed">
                        · {{ formatSpeed(item.speed_bps) }}</span
                      >
                      <span v-if="item.eta"> · {{ item.eta }}</span>
                    </span>
                  </li>
                </ul>
                <p v-else-if="downloadFilter === 'all'" class="home-muted">
                  {{ $t('No active downloads.') }}
                </p>
                <p v-else-if="!stuckItems.length" class="home-muted">{{ $t('No download problems.') }}</p>
                <ul v-if="widgetDebug && notesFor('downloads').length" class="home-debug">
                  <li v-for="(note, idx) in notesFor('downloads')" :key="idx">
                    <span class="home-debug-state" :data-state="note.state">{{ note.state }}</span>
                    <span>{{ note.source }} — {{ note.detail }}</span>
                  </li>
                </ul>
              </div>
            </article>
          </template>
          <template #playing>
            <article
              class="home-card glass-card home-card-playing"
              :class="{ 'has-backdrop': playingBackdrop }"
            >
              <img v-if="playingBackdrop" class="np-bg" :src="playingBackdrop" alt="" aria-hidden="true" />
              <header class="gh-head">
                <h3>{{ $t('Now playing') }}</h3>
                <span v-if="!homeStatus.playing.length" class="gh-status is-idle">{{
                  !statusLoaded
                    ? $t('Checking who is watching…')
                    : hasMediaServer
                      ? $t('Nobody is watching')
                      : $t('Install Jellyfin or Plex')
                }}</span>
                <span v-else class="np-count">{{ $t('{n} playing now', { n: homeStatus.playing.length }) }}</span>
              </header>
              <div
                v-if="homeStatus.playing.length"
                class="np-scroll"
                :tabindex="homeStatus.playing.length > 1 ? 0 : undefined"
                role="region"
                :aria-label="$t('Now playing')"
                @scroll.passive="onPlayingScroll"
              >
                <div
                  v-for="(nowItem, index) in homeStatus.playing"
                  :key="index"
                  class="np-slide"
                >
                  <img
                    v-if="nowItem.backdrop || nowItem.poster"
                    class="np-art"
                    :src="nowItem.backdrop || nowItem.poster"
                    loading="lazy"
                    decoding="async"
                    alt=""
                    aria-hidden="true"
                  />
                  <div class="np-hero">
                    <span
                      class="np-dot"
                      :class="{ 'is-paused': nowItem.paused }"
                      aria-hidden="true"
                    ></span>
                    <span
                      v-if="homeStatus.playing.length > 1"
                      class="gh-pill np-position"
                      :aria-label="
                        $t('Stream {current} of {total}', {
                          current: index + 1,
                          total: homeStatus.playing.length,
                        })
                      "
                    >
                      {{ index + 1 }}/{{ homeStatus.playing.length }}
                      <svg
                        viewBox="0 0 24 24"
                        fill="none"
                        stroke="currentColor"
                        stroke-width="2"
                        aria-hidden="true"
                      >
                        <path
                          :d="index === homeStatus.playing.length - 1 ? 'M15 6l-6 6 6 6' : 'M9 6l6 6-6 6'"
                        />
                      </svg>
                    </span>
                    <img
                      v-if="nowItem.logo && !missingLogos[nowItem.logo]"
                      class="np-logo"
                      :src="nowItem.logo"
                      :alt="nowItem.title"
                      @error="missingLogos[nowItem.logo] = true"
                    />
                    <strong v-else class="np-title" :title="nowItem.title">{{ nowItem.title }}</strong>
                  </div>
                  <component
                    :is="nowItem.url ? 'a' : 'div'"
                    class="np-bottom"
                    v-bind="
                      nowItem.url ? { href: nowItem.url, target: '_blank', rel: 'noopener noreferrer' } : {}
                    "
                    @click="nowItem.url && openApp($event, nowItem.source, nowItem.url)"
                  >
                    <span class="np-head">
                      <span v-if="nowPlayingFacts(nowItem)" class="np-meta">{{ nowPlayingFacts(nowItem) }}</span>
                      <span class="np-badge" :class="{ 'is-paused': nowItem.paused }">
                        <svg viewBox="0 0 16 16" aria-hidden="true">
                          <path d="M2 6v4M5 4v8M8 2v12M11 5v6M14 7v2" />
                        </svg>
                        {{ $t(playBadge(nowItem)) }}<template v-if="nowItem.paused"> {{ $t('· Paused') }}</template>
                      </span>
                    </span>
                    <template v-if="nowItem.duration_seconds > 0">
                      <span
                        class="np-progress"
                        role="progressbar"
                        :aria-label="$t('Progress')"
                        aria-valuemin="0"
                        aria-valuemax="100"
                        :aria-valuenow="nowItem.progress"
                        ><span :style="{ width: `${nowItem.progress}%` }"
                      /></span>
                      <span class="np-times">
                        <span>{{ clock(nowItem.position_seconds) }}</span>
                        <strong>{{ $t('{percent}%', { percent: nowItem.progress }) }}</strong>
                        <span>-{{ clock(nowItem.duration_seconds - nowItem.position_seconds) }}</span>
                      </span>
                    </template>
                    <span class="np-who">{{
                      [nowItem.user, nowItem.device_name, nowItem.client].filter(Boolean).join(' · ')
                    }}</span>
                    <span v-if="nowItem.location" class="np-where">{{ locationText(nowItem, $t) }}</span>
                  </component>
                </div>
              </div>
              <template v-else>
                <!-- The status pill already says nobody is watching; this line only explains the tile. -->
                <p v-if="statusLoaded && hasMediaServer" class="gh-empty">
                  <svg
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    stroke-width="2"
                    stroke-linejoin="round"
                    aria-hidden="true"
                  >
                    <path d="M8 5.5v13l10.5-6.5z" />
                  </svg>
                  <span>{{ $t('What plays on Jellyfin or Plex shows up here.') }}</span>
                </p>
              </template>
            </article>
          </template>
          <template #storage>
            <article class="home-card glass-card home-card-storage">
              <div class="gh-head">
                <h3>{{ $t('Storage') }}</h3>
                <span
                  v-if="storageStatus"
                  class="gh-status"
                  :style="{ '--dot': MOOD_COLORS[storageStatus.level] }"
                  >{{ storageStatus.text }}</span
                >
                <span v-else class="gh-status is-idle">{{
                  $t(statusLoaded ? 'No data folders found' : 'Checking disks…')
                }}</span>
              </div>
              <template v-if="fullestVolume">
                <div class="gh-figure">
                  <span class="gh-big"
                    >{{ fullestFree[0] }}<small>{{ fullestFree[1] }} {{ $t('free') }}</small></span
                  >
                  <span class="gh-label"
                    >{{ $t('of') }} {{ formatBytes(fullestVolume.total) }} ·
                    {{ Math.round(fullestVolume.percent) }}{{ $t('% used') }}</span
                  >
                </div>
                <span class="gh-meter" :class="`is-${storageStatus.level}`"
                  ><span :style="{ width: `${fullestVolume.percent}%` }"
                /></span>
                <div class="gh-pills">
                  <span v-for="volume in homeStatus.storage" :key="volume.labels.join()" class="gh-pill">
                    <svg
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      stroke-width="2"
                      stroke-linecap="round"
                      aria-hidden="true"
                    >
                      <rect x="3" y="6" width="18" height="12" rx="2.5" />
                      <path d="M7 14h.01M11 14h6" />
                    </svg>
                    {{ volume.labels.join(' · ')
                    }}<template v-if="homeStatus.storage.length > 1">
                      · {{ Math.round(volume.percent) }}%</template
                    >
                  </span>
                </div>
              </template>
            </article>
          </template>
          <template #server>
            <article class="home-card glass-card home-card-server">
              <div v-if="homeStatus.server && netChart" class="sv-chart">
                <svg
                  class="sv-spark"
                  viewBox="0 0 100 40"
                  preserveAspectRatio="none"
                  role="img"
                  :aria-label="netChart.label"
                  @pointermove="onNetHover"
                  @pointerleave="netHoverIdx = -1"
                >
                  <defs>
                    <linearGradient id="sv-down-fill" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" style="stop-color: var(--series-down); stop-opacity: 0.35" />
                      <stop offset="100%" style="stop-color: var(--series-down); stop-opacity: 0" />
                    </linearGradient>
                    <linearGradient id="sv-up-fill" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" style="stop-color: var(--series-up); stop-opacity: 0.3" />
                      <stop offset="100%" style="stop-color: var(--series-up); stop-opacity: 0" />
                    </linearGradient>
                  </defs>
                  <path :d="netChart.downArea" fill="url(#sv-down-fill)" />
                  <path :d="netChart.upArea" fill="url(#sv-up-fill)" />
                  <path class="sv-line is-down" :d="netChart.down" />
                  <path class="sv-line is-up" :d="netChart.up" />
                  <line
                    v-if="netChart.hoverX != null"
                    class="sv-cross"
                    :x1="netChart.hoverX"
                    y1="0"
                    :x2="netChart.hoverX"
                    y2="40"
                  />
                </svg>
                <span
                  class="sv-end is-down"
                  :style="{ left: `${netChart.end.x}%`, top: `${netChart.end.down}%` }"
                  aria-hidden="true"
                ></span>
                <span
                  class="sv-end is-up"
                  :style="{ left: `${netChart.end.x}%`, top: `${netChart.end.up}%` }"
                  aria-hidden="true"
                ></span>
              </div>
              <div class="gh-head">
                <h3>{{ $t('Server') }}</h3>
                <span
                  v-if="serverStatus"
                  class="gh-status"
                  :style="{ '--dot': MOOD_COLORS[serverStatus.level] }"
                  >{{ serverStatus.text }}</span
                >
                <span v-else class="gh-status is-idle">{{ $t('Reading the server…') }}</span>
              </div>
              <template v-if="homeStatus.server">
                <div class="sv-figures">
                  <div class="gh-figure">
                    <span class="gh-big"
                      >{{ Math.round(homeStatus.server.cpu_percent) }}<small>%</small></span
                    >
                    <span class="gh-label">{{ $t('CPU') }}</span>
                  </div>
                  <div class="gh-figure">
                    <span class="gh-big"
                      >{{ Math.round(homeStatus.server.memory_percent) }}<small>%</small></span
                    >
                    <span class="gh-label"
                      >{{ $t('Memory')
                      }}<span class="sv-mem-bytes">
                        · {{ formatBytes(homeStatus.server.memory_used) }} {{ $t('of') }}
                        {{ formatBytes(homeStatus.server.memory_total) }}</span
                      ></span
                    >
                  </div>
                  <div class="gh-figure sv-net-figure">
                    <span class="gh-big"
                      >{{ netParts(netShown?.rxRate)[0]
                      }}<small>{{ netParts(netShown?.rxRate)[1] }} <b class="sv-key">↓</b></small></span
                    >
                    <span class="gh-label"
                      >{{ netAgo || $t('Network')
                      }}<template v-if="netShown">
                        · <b class="sv-key is-up">↑</b> {{ netRate(netShown.txRate) }}</template
                      ></span
                    >
                  </div>
                </div>
                <div class="gh-pills sv-pills">
                  <span class="gh-pill">
                    <svg
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      stroke-width="2"
                      stroke-linecap="round"
                      aria-hidden="true"
                    >
                      <rect x="6" y="6" width="12" height="12" rx="2" />
                      <path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4" />
                    </svg>
                    {{ homeStatus.server.cpu_count }} {{ $t('cores') }}
                  </span>
                  <span v-if="homeStatus.server.temperature != null" class="gh-pill">
                    <svg
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      stroke-width="2"
                      stroke-linecap="round"
                      aria-hidden="true"
                    >
                      <path d="M14 14.76V4a2 2 0 0 0-4 0v10.76a4 4 0 1 0 4 0z" />
                    </svg>
                    {{ Math.round(homeStatus.server.temperature) }} °C
                  </span>
                  <span class="gh-pill">
                    <svg
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      stroke-width="2"
                      stroke-linecap="round"
                      aria-hidden="true"
                    >
                      <circle cx="12" cy="12" r="9" />
                      <path d="M12 7v5l3 2" />
                    </svg>
                    {{ $t('Up') }} {{ upFor(homeStatus.server.uptime_seconds) }}
                  </span>
                </div>
              </template>
            </article>
          </template>
          <template #attention>
            <article class="home-card glass-card home-card-attention">
              <div class="gh-head">
                <h3>{{ $t('Needs attention') }}</h3>
                <span
                  v-if="statusLoaded"
                  class="gh-status"
                  :style="{ '--dot': MOOD_COLORS[attentionStatus.level] }"
                  >{{ attentionStatus.text }}</span
                >
                <span v-else class="gh-status is-idle">{{ $t('Checking…') }}</span>
              </div>
              <div class="home-card-body">
                <ol v-if="homeStatus.attention.length" class="at-timeline">
                  <li v-for="(item, idx) in homeStatus.attention" :key="idx">
                    <a :href="item.href" class="at-item" :class="`is-${item.level}`">
                      <span class="at-dot" aria-hidden="true"></span>
                      <span class="at-text">
                        <strong>{{ item.title }}</strong>
                        <span class="gh-label">{{ item.detail }}</span>
                      </span>
                      <span class="at-kind">{{
                        $t(
                          item.level === 'problem'
                            ? 'Problem'
                            : item.level === 'warning'
                              ? 'Warning'
                              : 'Update',
                        )
                      }}</span>
                    </a>
                  </li>
                </ol>
                <p v-else-if="statusLoaded" class="gh-empty">
                  <svg
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    stroke-width="2"
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    aria-hidden="true"
                  >
                    <path d="M5 12.5l4.5 4.5L19 7.5" />
                  </svg>
                  <span>{{ $t('Apps, VPN, tunnel, updates and disks look fine.') }}</span>
                </p>
              </div>
            </article>
          </template>
          <template #other>
            <article class="home-card glass-card home-card-other">
              <div class="home-widget-head">
                <h3>{{ $t('Other downloads') }}</h3>
                <span v-if="otherDownloads.length" class="home-card-stat">{{ otherDownloads.length }}</span>
              </div>
              <div class="home-card-body">
                <ul v-if="otherDownloads.length" class="od-list">
                  <li v-for="item in otherDownloads" :key="`${item.source}:${item.id}`" class="od-item">
                    <span class="od-icon" :title="$t(otherKind(item)[0])">
                      <svg
                        viewBox="0 0 24 24"
                        fill="none"
                        stroke="currentColor"
                        stroke-width="2"
                        stroke-linecap="round"
                        stroke-linejoin="round"
                        role="img"
                        :aria-label="$t(otherKind(item)[0])"
                      >
                        <path :d="otherKind(item)[1]" />
                      </svg>
                    </span>
                    <span class="od-text">
                      <strong :title="item.title">{{ item.title }}</strong>
                      <span class="home-muted home-dl-meta">{{ otherMeta(item) }}</span>
                    </span>
                    <span v-if="!item.done" class="home-dl-pct font-mono">{{ item.progress }}%</span>
                  </li>
                </ul>
                <p v-else-if="otherLoaded" class="home-muted">
                  {{ $t('Nothing besides films and series.') }}
                </p>
                <p v-else class="home-muted">{{ $t('Checking the download clients…') }}</p>
              </div>
            </article>
          </template>
        </HomeGrid>
      </div>
      <HomeEditBar
        v-if="editing"
        :bp="activeBp"
        :preview-options="previewOptions"
        :not-on="notOn"
        :toast="toast"
        :dock-offset="dockHidden ? 0 : dockHeight"
        :saves="homeGridSaves"
        @preview="previewBp = $event === viewportBp ? '' : $event"
        @add="pickerOpen = true"
        @done="editing = false"
        @undo="undoToast"
      />
      <HomeWidgetPicker
        v-if="editing && pickerOpen"
        :categories="pickerCategories"
        :layout="visibleGrid"
        :bp="activeBp"
        :elsewhere="elsewhere"
        :widget-slots="gridRef?.widgetSlots"
        :grid="gridRef?.metrics""
        @add="addWidget"
        @remove="removeWidget"
        @close="pickerOpen = false"
      >
      </HomeWidgetPicker>
      <HomeGridSheet
        v-if="editing && sheetItem"
        :key="sheet.id"
        :bp="activeBp"
        :item="sheetItem"
        @resize="resizeWidget"
        @remove="removeWidget(sheet.id)"
        @close="sheet = null"
      />
      <p v-if="!showWidgets" class="home-muted">
        {{
          $t(
            'Calendar, downloads, recently added, trending, and requests appear after Sonarr, Radarr, download clients, Jellyfin, Plex, or Seerr are running.',
          )
        }}
        {{ $t('Turn on Widget debug in Settings → Diagnostics to see why a source is skipped or failing.') }}
      </p>
    </template>
    <article v-if="!loading && widgetDebug" class="home-widget glass-card home-debug-panel">
      <h3>{{ $t('Widget debug') }}</h3>
      <p class="home-muted">
        {{
          $t(
            'Per-source status for Home. API keys are never shown. Toggle this under Settings → Diagnostics, or add',
          )
        }}
        <code>?debug=1</code> {{ $t('to the URL.') }}
      </p>
      <ul v-if="widgetNotes.length" class="home-debug">
        <li v-for="(note, idx) in widgetNotes" :key="idx">
          <span class="home-debug-state" :data-state="note.state">{{ note.state }}</span>
          <span>{{ note.widget }} / {{ note.source }} — {{ note.detail }}</span>
        </li>
      </ul>
      <p v-else class="home-muted">{{ $t('No widget sources reported yet. Reload Home.') }}</p>
    </article>
    <dialog
      ref="reviewDialog"
      class="glass-dialog home-review-dialog"
      :aria-label="$t('Review request')"
      @close="pendingReview = null"
      @cancel="reviewBusy && $event.preventDefault()"
    >
      <template v-if="pendingReview">
        <h2>{{ pendingReview.title }}</h2>
        <p v-if="pendingReview.detail">{{ $t('Requested by {name}', { name: pendingReview.detail }) }}</p>
        <p v-if="reviewError" role="alert" class="ui-alert ui-alert-error">{{ reviewError }}</p>
        <div class="home-review-actions">
          <button
            type="button"
            class="ui-btn ui-btn-ghost"
            :disabled="reviewBusy"
            @click="reviewDialog.close()"
          >
            {{ $t('Cancel') }}
          </button>
          <button
            type="button"
            class="ui-btn ui-btn-ghost"
            :disabled="reviewBusy"
            @click="reviewRequest('decline')"
          >
            {{ $t('Decline') }}
          </button>
          <button
            type="button"
            class="ui-btn ui-btn-primary"
            :disabled="reviewBusy"
            @click="reviewRequest('approve')"
          >
            {{ $t('Approve') }}
          </button>
        </div>
      </template>
    </dialog>
    <Teleport to="body">
      <div v-if="trendingDetail" class="modal-backdrop" @click.self="closeTrending">
        <div
          class="modal-content glass-dialog home-title-dialog"
          tabindex="-1"
          role="dialog"
          aria-modal="true"
          aria-labelledby="home-title-heading"
          @keydown="trapDialogTab($event, $event.currentTarget)"
        >
          <div class="home-title-head">
            <h3 id="home-title-heading">{{ trendingDetail.data?.title || trendingDetail.item.title }}</h3>
            <button type="button" class="ui-btn ui-btn-ghost" @click="closeTrending">
              {{ $t('Close') }}
            </button>
          </div>
          <p v-if="trendingDetail.error" class="home-notice home-notice-error" role="alert">
            {{ trendingDetail.error }}
          </p>
          <div v-else class="home-title-body">
            <img
              v-if="trendingDetail.data?.poster || trendingDetail.item.poster"
              :src="trendingDetail.data?.poster || trendingDetail.item.poster"
              loading="lazy"
              decoding="async"
              alt=""
              class="home-title-poster"
            />
            <div>
              <p class="home-title-meta">
                <span v-if="mediaKind(trendingDetail.item)" class="media-badge">{{
                  $t(MEDIA_LABELS[mediaKind(trendingDetail.item)])
                }}</span>
                <span>{{ trendingDetail.data?.year || trendingDetail.item.detail }}</span>
                <span v-if="statusLabel(trendingDetail.data || trendingDetail.item)">{{
                  statusLabel(trendingDetail.data || trendingDetail.item)
                }}</span>
              </p>
              <p v-if="trendingDetail.data?.overview" class="home-title-overview">
                {{ trendingDetail.data.overview }}
              </p>
              <p v-else-if="trendingDetail.loading" class="home-muted" role="status">
                {{ $t('Loading title…') }}
              </p>
              <p v-else class="home-title-overview home-muted">{{ $t('No overview from Seerr.') }}</p>
              <ul v-if="trendingRatings.length" class="home-title-ratings" :aria-label="$t('Ratings')">
                <li v-for="row in trendingRatings" :key="row.label">
                  <span>{{ row.label }}</span> {{ row.value }}
                </li>
              </ul>
              <p v-else-if="!trendingDetail.pending" class="home-muted">
                {{ $t('Seerr did not include ratings.') }}
              </p>
            </div>
          </div>
          <StreamingAvailability
            :streaming="trendingDetail.data?.streaming"
            :series="mediaKind(trendingDetail.item) === 'tv'"
            @setup="closeTrending"
          />
          <div
            v-if="youtubeIdFromUrl(trendingDetail.data?.trailer) || trendingDetail.item.can_request"
            class="home-request-actions"
          >
            <button
              v-if="trendingDetail.data?.trailer && youtubeIdFromUrl(trendingDetail.data.trailer)"
              type="button"
              class="ui-btn ui-btn-primary"
              @click="openTrailer(trendingDetail.data)"
            >
              {{ $t('Trailer') }}
            </button>
            <button
              v-if="trendingDetail.item.can_request"
              type="button"
              class="ui-btn"
              :disabled="requestBusy === resultKey(trendingDetail.item)"
              @click="requestTitle(trendingDetail.item)"
            >
              {{
                requestBusy === resultKey(trendingDetail.item)
                  ? $t('Requesting…')
                  : $t(trendingDetail.item.mediaType === 'tv' ? 'Request seasons' : 'Request')
              }}
            </button>
          </div>
        </div>
      </div>
      <div v-if="trailerPlayer" class="modal-backdrop home-trailer-backdrop" @click.self="closeTrailer">
        <div
          class="modal-content glass-dialog home-trailer-dialog"
          tabindex="-1"
          role="dialog"
          aria-modal="true"
          aria-labelledby="home-trailer-heading"
        >
          <div class="home-title-head">
            <h3 id="home-trailer-heading">{{ trailerPlayer.title }}</h3>
            <button type="button" class="ui-btn ui-btn-ghost" @click="closeTrailer">{{ $t('Close') }}</button>
          </div>
          <div class="home-trailer-frame">
            <iframe
              :src="trailerPlayer.embedUrl"
              :title="trailerPlayer.title"
              allow="
                accelerometer;
                autoplay;
                clipboard-write;
                encrypted-media;
                gyroscope;
                picture-in-picture;
                web-share;
              "
              allowfullscreen
              referrerpolicy="strict-origin-when-cross-origin"
            ></iframe>
          </div>
        </div>
      </div>
      <div v-if="requestChoice" class="modal-backdrop" @click.self="!requestBusy && (requestChoice = null)">
        <form
          class="modal-content glass-dialog home-request-dialog"
          tabindex="-1"
          role="dialog"
          aria-modal="true"
          aria-labelledby="home-request-title"
          @keydown="trapDialogTab($event, $event.currentTarget)"
          @submit.prevent="confirmRequest"
        >
          <h3 id="home-request-title">{{ $t('Request') }} {{ requestChoice.item.title }}</h3>
          <p v-if="requestChoice.loading" role="status" class="home-muted">
            {{ $t('Loading request options…') }}
          </p>
          <p v-if="requestChoice.error" role="alert" class="home-notice home-notice-error">
            {{ requestChoice.error }}
          </p>
          <fieldset
            v-if="requestChoice.seasons.length"
            class="home-request-seasons"
            :disabled="!!requestBusy"
          >
            <legend>{{ $t('Select seasons') }}</legend>
            <label v-for="season in requestChoice.seasons" :key="season">
              <input v-model="requestChoice.selected" type="checkbox" :value="season" />
              {{ season === 0 ? $t('Specials') : $t('Season {number}', { number: season }) }}
            </label>
          </fieldset>
          <p
            v-else-if="
              requestChoice.item.mediaType === 'tv' && !requestChoice.loading && !requestChoice.error
            "
            class="home-muted"
          >
            {{ $t('No seasons left to request.') }}
          </p>
          <p v-if="choiceServer" class="home-muted">{{ $t('Choose where Seerr should add it.') }}</p>
          <label v-if="requestChoice.servers.length > 1" class="home-request-field">
            {{ $t('Server') }}
            <UiSelect
              :model-value="requestChoice.serverId"
              :options="
                requestChoice.servers.map((server) => ({
                  value: server.id,
                  label: server.name + (server.is4k ? ' (4K)' : ''),
                }))
              "
              @update:model-value="onRequestServer"
            />
          </label>
          <label v-if="choiceServer?.profiles.length > 1" class="home-request-field">
            {{ $t('Quality profile') }}
            <UiSelect
              v-model="requestChoice.profileId"
              :options="choiceServer.profiles.map((profile) => ({ value: profile.id, label: profile.name }))"
            />
          </label>
          <label v-if="choiceServer?.folders.length > 1" class="home-request-field">
            {{ $t('Folder') }}
            <UiSelect
              v-model="requestChoice.rootFolder"
              :options="choiceServer.folders.map((folder) => ({ value: folder.path, label: folder.path }))"
            />
          </label>
          <label v-if="choiceServer?.languages.length > 1" class="home-request-field">
            {{ $t('Language profile') }}
            <UiSelect
              v-model="requestChoice.languageProfileId"
              :options="
                choiceServer.languages.map((language) => ({ value: language.id, label: language.name }))
              "
            />
          </label>
          <div class="home-request-actions">
            <button type="button" class="ui-btn" :disabled="!!requestBusy" @click="requestChoice = null">
              {{ $t('Cancel') }}
            </button>
            <button
              type="submit"
              class="ui-btn ui-btn-primary"
              :disabled="
                !requestChoice.ready ||
                !!requestBusy ||
                (requestChoice.item.mediaType === 'tv' && !requestChoice.selected.length)
              "
            >
              {{ requestBusy === resultKey(requestChoice.item) ? $t('Requesting…') : $t('Request') }}
            </button>
          </div>
        </form>
      </div>
    </Teleport>
  </section>
</template>

<style scoped src="./homepagePanel.css"></style>
