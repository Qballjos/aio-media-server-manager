/**
 * Home's looks: widget ids grouped into categories for the picker, the availability of each look, and the adapters
 * that turn every data source into one item shape. No Vue in here, so node:test can load it.
 */

import { MEMBER_WIDGETS } from './memberHomeLayout.js'
import { WIDGETS } from './homeGrid.js'

const DAY = 24 * 60 * 60 * 1000

const str = (value) => (value == null ? '' : String(value))
const num = (value) => (value == null || value === '' || !Number.isFinite(Number(value)) ? null : Number(value))

/** Every adapter returns this shape; the source row is kept in `raw`. */
function make(raw, fields) {
  return {
    key: '',
    title: '',
    line: '',
    poster: '',
    backdrop: '',
    hero: '',
    banner: '',
    logo: '',
    date: '',
    url: '',
    app: '',
    state: '',
    progress: null,
    askedBy: '',
    ...fields,
    raw,
  }
}

/** Each category lists its entries; `ids` are source alternatives, the first one available is offered. */
export const CATEGORIES = [
  {
    id: 'new',
    label: 'New',
    entries: [
      { ids: ['arrnew', 'holynew'], label: 'New list', hint: 'The newest titles from Sonarr, Radarr or HolyArrs.' },
      { ids: ['recent'], label: 'Recently added', hint: 'The newest titles on your media server.' },
      { ids: ['newCarousel'], label: 'Cover carousel', hint: 'Covers slide sideways, one title at a time.' },
      { ids: ['newBillboard'], label: 'Billboard', hint: 'One large title with its backdrop.' },
      { ids: ['newPosters'], label: 'Posters only', hint: 'A wall of posters with no text.' },
      { ids: ['newBanners'], label: 'Banners only', hint: 'Wide backdrops stacked one under another.' },
      { ids: ['newSpotlight'], label: 'Spotlight', hint: 'One featured title with a short list beside it.' },
    ],
  },
  {
    id: 'trending',
    label: 'Trending',
    entries: [
      { ids: ['trending', 'arrtrending'], label: 'Trending list', hint: 'What is trending this week.' },
      { ids: ['trendTop'], label: 'Top 10 films', hint: 'This week\'s top ten films, ranked.' },
      { ids: ['trendTopTv'], label: 'Top 10 series', hint: 'This week\'s top ten series, ranked.' },
      { ids: ['trendMosaic'], label: 'Mosaic', hint: 'Trending titles in a tiled mosaic.' },
      { ids: ['trendSpotlight'], label: 'Trending spotlight', hint: 'One trending title in focus.' },
    ],
  },
  {
    id: 'requested',
    label: 'Requested',
    entries: [
      { ids: ['requests'], label: 'Requests', hint: 'Requests and their current state.' },
      { ids: ['approvals'], label: 'Pending requests', hint: 'Requests waiting for an approval.' },
      { ids: ['arrasks', 'holyasks'], label: 'Request progress', hint: 'Each request from asked to available.' },
      { ids: ['reqPipeline'], label: 'Pipeline', hint: 'Requests as stages in one row.' },
      { ids: ['reqTiles'], label: 'Poster tiles', hint: 'Requested titles as poster tiles.' },
    ],
  },
  {
    id: 'calendar',
    label: 'Calendar',
    entries: [
      { ids: ['calendar'], label: 'Calendar', hint: 'A month of upcoming releases.' },
      { ids: ['arrsoon', 'holysoon'], label: 'Coming up', hint: 'Upcoming episodes and releases in order.' },
      { ids: ['arragenda'], label: 'Agenda', hint: 'The next weeks, day by day.' },
      { ids: ['arrbrief'], label: 'Series and movies', hint: 'A short brief of what is coming.' },
      { ids: ['calWeek'], label: 'Week strip', hint: 'Seven days in one strip of posters.' },
      { ids: ['calTimeline'], label: 'Poster timeline', hint: 'Upcoming posters along a timeline.' },
      { ids: ['calNext'], label: 'Next up', hint: 'Only the next release, large.' },
    ],
  },
  {
    id: 'downloads',
    label: 'Downloads',
    entries: [
      { ids: ['downloads'], label: 'Download list', hint: 'Everything downloading right now.' },
      { ids: ['other'], label: 'Other downloads', hint: 'Downloads that are not from Sonarr or Radarr.' },
      { ids: ['arrbusy'], label: 'Sonarr and Radarr queue', hint: 'Downloads from Sonarr and Radarr.' },
      { ids: ['dlPosters'], label: 'Download posters', hint: 'Downloading titles shown as posters.' },
      { ids: ['dlSpeed'], label: 'Speed', hint: 'The current download speed.' },
    ],
  },
  {
    id: 'playing',
    label: 'Now playing',
    entries: [
      { ids: ['playing'], label: 'Now playing', hint: 'What is playing on your media server.' },
      { ids: ['playBackdrop'], label: 'Backdrop', hint: 'What is playing, over its backdrop.' },
    ],
  },
  {
    id: 'system',
    label: 'System',
    entries: [
      { ids: ['storage'], label: 'Storage', hint: 'How full your disks are.' },
      { ids: ['sysRing'], label: 'Storage ring', hint: 'Disk use as a ring.' },
      { ids: ['server'], label: 'Server', hint: 'The server at a glance.' },
      { ids: ['sysStats'], label: 'Stat tiles', hint: 'The main numbers as tiles.' },
      { ids: ['attention'], label: 'Needs attention', hint: 'Anything that needs a look.' },
      { ids: ['sysChecklist'], label: 'Health checklist', hint: 'Each service with a tick or a warning.' },
      { ids: ['sysStrip'], label: 'Status strip', hint: 'One thin row of service status.' },
    ],
  },
  {
    id: 'basics',
    label: 'Basics',
    entries: [
      { ids: ['greeting'], label: 'Greeting', hint: 'A hello and the date.' },
      { ids: ['searchbar'], label: 'Search', hint: 'A search bar for your apps.' },
      { ids: ['holyarrs'], label: 'HolyArrs', hint: 'Opens HolyArrs.' },
    ],
  },
]

/** The member's Home: only member-safe looks, from /api/media-discovery/* rows. */
const MEMBER_CATEGORIES = [
  {
    id: 'new',
    label: 'New',
    entries: [
      { ids: ['recent'], label: 'Newly available', hint: 'Titles added to your server lately.' },
      { ids: ['newCarousel'], label: 'Cover carousel', hint: 'Covers slide sideways, one title at a time.' },
      { ids: ['newBillboard'], label: 'Billboard', hint: 'One large title with its backdrop.' },
      { ids: ['newPosters'], label: 'Posters only', hint: 'A wall of posters with no text.' },
      { ids: ['newBanners'], label: 'Banners only', hint: 'Wide backdrops stacked one under another.' },
      { ids: ['newSpotlight'], label: 'Spotlight', hint: 'One featured title with a short list beside it.' },
    ],
  },
  {
    id: 'trending',
    label: 'Trending',
    entries: [
      { ids: ['trending'], label: 'Trending list', hint: 'What is trending this week.' },
      { ids: ['trendTop'], label: 'Top 10 films', hint: 'This week\'s top ten films, ranked.' },
      { ids: ['trendTopTv'], label: 'Top 10 series', hint: 'This week\'s top ten series, ranked.' },
      { ids: ['trendMosaic'], label: 'Mosaic', hint: 'Trending titles in a tiled mosaic.' },
      { ids: ['trendSpotlight'], label: 'Trending spotlight', hint: 'One trending title in focus.' },
    ],
  },
  {
    id: 'requested',
    label: 'Requested',
    entries: [
      { ids: ['requests'], label: 'My requests', hint: 'Your requests and their state.' },
      { ids: ['reqPipeline'], label: 'Pipeline', hint: 'Your requests as stages in one row.' },
      { ids: ['reqTiles'], label: 'Poster tiles', hint: 'Your requested titles as poster tiles.' },
    ],
  },
  {
    id: 'calendar',
    label: 'Calendar',
    entries: [
      { ids: ['calendar'], label: 'Calendar', hint: 'A month of upcoming releases.' },
      { ids: ['calNext'], label: 'Next up', hint: 'Only the next release, large.' },
      { ids: ['calWeek'], label: 'Week strip', hint: 'Seven days in one strip of posters.' },
      { ids: ['calTimeline'], label: 'Poster timeline', hint: 'Upcoming posters along a timeline.' },
    ],
  },
  {
    id: 'watching',
    label: 'Watching',
    entries: [{ ids: ['resume'], label: 'Continue watching', hint: 'Pick up where you stopped.' }],
  },
  {
    id: 'basics',
    label: 'Basics',
    entries: [
      { ids: ['greeting'], label: 'Greeting', hint: 'A hello and the date.' },
      { ids: ['searchbar'], label: 'Search', hint: 'A search bar for the catalog.' },
    ],
  },
  {
    id: 'account',
    label: 'Account',
    entries: [
      { ids: ['limits'], label: 'Request limits', hint: 'How many requests you have left.' },
      { ids: ['support'], label: 'Support', hint: 'Who to ask for help.' },
    ],
  },
]

/** Keeps the first allowed id of each entry; drops entries with none, then empty categories. */
function reduceCategories(categories, allowed) {
  return categories
    .map((category) => ({
      id: category.id,
      label: category.label,
      entries: category.entries.flatMap((entry) => {
        const id = entry.ids.find(allowed)
        return id ? [{ id, label: entry.label, hint: entry.hint }] : []
      }),
    }))
    .filter((category) => category.entries.length)
}

/**
 * Older looks that a new look replaces. Their ids stay in WIDGETS and saved layouts, so widgets already on Home keep
 * rendering and can be removed; the admin picker stops offering them where a new look of the category is offered.
 */
const RETIRED = new Set([
  'arrnew',
  'holynew',
  'recent',
  'trending',
  'arrtrending',
  'arrasks',
  'holyasks',
  'requests',
  'arrsoon',
  'holysoon',
  'arrbrief',
  'arrbusy',
  'playing',
  'storage',
  'server',
  'attention',
])
/** Ids that are not new looks: the older ones the picker still offers, and the retired ones. */
const NOT_NEW = new Set([...RETIRED, 'approvals', 'downloads', 'other', 'calendar', 'arragenda', 'greeting', 'searchbar', 'holyarrs'])

/** The retired ids the admin picker hides, given the unavailable ids: only in a category with an available new look. */
export function hiddenRetiredIds(unavailableIds = []) {
  const gone = new Set(unavailableIds)
  const hidden = []
  for (const category of CATEGORIES) {
    const hasNew = category.entries.some((entry) => entry.ids.some((id) => !NOT_NEW.has(id) && !gone.has(id)))
    if (!hasNew) continue
    for (const entry of category.entries) for (const id of entry.ids) if (RETIRED.has(id)) hidden.push(id)
  }
  return hidden
}

/**
 * The Home grid's own widget copy for a picker preview is drawn from the widget id, so `entries` carry no preview id.
 * liveEl gives the ref a Home template keeps: a picker preview copy never takes it, so the live widget keeps its ref.
 */
export function liveEl(current, el) {
  if (el) return el.closest?.('[data-home-preview]') ? current : el
  return current?.isConnected ? current : null
}

/** The picker's categories without the ids in `unavailableIds` and without the retired ids a new look replaces. */
export function pickerCategories(unavailableIds = []) {
  const gone = new Set([...unavailableIds, ...hiddenRetiredIds(unavailableIds)])
  return reduceCategories(CATEGORIES, (id) => !gone.has(id))
}

/** The member picker: member-safe looks only. */
export function memberPickerCategories() {
  return reduceCategories(MEMBER_CATEGORIES, (id) => Object.hasOwn(MEMBER_WIDGETS, id))
}

/** The category id a widget id belongs to, or null. */
export function categoryOf(id) {
  return CATEGORIES.find((category) => category.entries.some((entry) => entry.ids.includes(id)))?.id ?? null
}

const anyNew = (ctx) => ctx.sonarr || ctx.radarr || ctx.holyarrs || ctx.hasMediaServer
const trendingOk = (ctx) => ctx.seerr && !ctx.holyOnly
const requestsOk = (ctx) => ctx.seerr || ctx.holyarrs
const calendarOk = (ctx) => ctx.sonarr || ctx.radarr || ctx.holyarrs

/** Whether each widget has a data source in this setup. Anything not listed is always available. */
const AVAILABLE = {
  arrnew: (c) => c.sonarr || c.radarr,
  holynew: (c) => c.holyarrs,
  recent: (c) => c.hasMediaServer,
  newCarousel: anyNew,
  newBillboard: anyNew,
  newPosters: anyNew,
  newBanners: anyNew,
  newSpotlight: anyNew,
  trending: trendingOk,
  arrtrending: trendingOk,
  trendTop: trendingOk,
  trendTopTv: trendingOk,
  trendMosaic: trendingOk,
  trendSpotlight: trendingOk,
  requests: requestsOk,
  approvals: requestsOk,
  arrasks: (c) => c.seerr,
  holyasks: (c) => c.holyarrs,
  reqPipeline: requestsOk,
  reqTiles: requestsOk,
  calendar: calendarOk,
  arrsoon: (c) => c.sonarr || c.radarr,
  holysoon: (c) => c.holyarrs,
  arragenda: (c) => c.sonarr || c.radarr,
  arrbrief: (c) => c.sonarr || c.radarr || c.seerr,
  calWeek: calendarOk,
  calTimeline: calendarOk,
  calNext: calendarOk,
  playing: (c) => c.hasMediaServer,
  playBackdrop: (c) => c.hasMediaServer,
  holyarrs: (c) => c.holyarrs,
}

/**
 * Ids in WIDGETS with no data source. ctx = {apps:[names], holyOnly, hasMediaServer, seerr}; the app names set the
 * sonarr, radarr and holyarrs flags.
 */
export function unavailableLooks(ctx = {}) {
  const apps = new Set(ctx.apps || [])
  const flags = {
    sonarr: apps.has('sonarr'),
    radarr: apps.has('radarr'),
    holyarrs: apps.has('holyarrs'),
    seerr: !!ctx.seerr || apps.has('seerr'),
    holyOnly: !!ctx.holyOnly,
    hasMediaServer: !!ctx.hasMediaServer,
  }
  return Object.keys(WIDGETS).filter((id) => AVAILABLE[id] && !AVAILABLE[id](flags))
}

/**
 * Where a feed row opens, as the HolyArrs feed draws it: the library title first, else the row's own page. HolyArrs
 * rows have no page of their own, so they link into HolyArrs at `holyUrl`.
 */
function feedTarget(row, holyUrl) {
  if (row.play_url) return { url: str(row.play_url), app: str(row.play_app) || 'holyarrs' }
  if (row.open_url) return { url: str(row.open_url), app: str(row.open_app) || 'holyarrs' }
  const base = str(holyUrl).replace(/\/$/, '')
  return { url: holyUrl ? base + str(row.href) : str(row.href), app: 'holyarrs' }
}

/** Items for the New looks: HolyArrs or Sonarr/Radarr rows, else the media server's recent titles. */
export function newItems(ctx = {}) {
  const holy = !!ctx.holyOnly
  const feed = holy ? ctx.holyFeed : ctx.arrFeed
  const rows = feed?.new || []
  if (rows.length) {
    return rows.map((row, i) =>
      make(row, {
        key: `new-${i}`,
        title: str(row.name),
        line: str(row.line),
        poster: str(row.poster),
        backdrop: str(row.backdrop),
        hero: str(row.hero),
        banner: str(row.banner),
        logo: str(row.logo),
        date: str(row.date),
        ...feedTarget(row, holy ? ctx.holyUrl : ''),
      }),
    )
  }
  return (ctx.recent || []).map((row, i) =>
    make(row, {
      key: `recent-${i}`,
      title: str(row.title),
      line: str(row.detail),
      poster: str(row.poster),
      date: str(row.when),
      url: str(row.url),
      app: str(row.source),
    }),
  )
}

/** Items for the trending looks, from the snapshot's Seerr trending list. */
export function trendingItems(rows) {
  return (rows || []).map((row, i) =>
    make(row, {
      key: `trend-${i}`,
      title: str(row.title),
      line: str(row.detail),
      poster: str(row.poster),
      backdrop: str(row.backdrop),
      url: str(row.url),
      app: 'seerr',
    }),
  )
}

/** This week's top ten films or series, in rank order. Titles already in the library are marked, not hidden. */
export function topItems(rows) {
  return (rows || []).map((row, i) =>
    make(row, {
      key: `top-${row.mediaType}-${row.mediaId ?? i}`,
      title: str(row.title),
      line: str(row.detail),
      poster: str(row.poster),
      backdrop: str(row.backdrop),
      url: str(row.url),
      app: 'seerr',
      inLibrary: row.status === 'available' || row.status === 'partial',
      topList: true,
    }),
  )
}

/** Items for the request looks: who asked for what, and how far it has got. */
export function requestItems(ctx = {}) {
  const feed = ctx.holyOnly ? ctx.holyFeed : ctx.arrFeed
  return (feed?.asks || []).map((row, i) =>
    make(row, {
      key: str(row.id) || `ask-${i}`,
      title: str(row.name),
      line: str(row.state_label || row.state),
      poster: str(row.poster),
      state: str(row.state),
      askedBy: str(row.asked_by),
      progress: num(row.progress),
      url: str(row.open_url || row.href),
      app: str(row.open_app) || 'seerr',
    }),
  )
}

/** Upcoming releases only, soonest first. `ctx.now` is optional and defaults to the current time. */
export function calendarItems(ctx = {}) {
  const feed = ctx.holyOnly ? ctx.holyFeed : ctx.arrFeed
  const from = (ctx.now ?? Date.now()) - DAY
  return (feed?.soon || [])
    .map((row, i) => ({ row, i, when: Date.parse(row.date) }))
    .filter(({ when }) => Number.isFinite(when) && when >= from)
    .sort((a, b) => a.when - b.when)
    .map(({ row, i }) => {
      const parts = []
      if (row.season != null && row.episode != null) parts.push(`S${row.season}E${row.episode}`)
      if (row.episode_name) parts.push(str(row.episode_name))
      if (row.network) parts.push(str(row.network))
      return make(row, {
        key: `soon-${i}`,
        title: str(row.name),
        line: parts.join(' · ') || str(row.kind),
        poster: str(row.poster),
        backdrop: str(row.image),
        date: str(row.date),
        url: str(row.open_url || row.href),
        app: str(row.open_app),
        state: str(row.state),
      })
    })
}

/** Items for the download looks, from the snapshot's download queues or the arr queues. */
export function downloadItems(downloads) {
  return (downloads || []).map((row, i) => {
    const total = num(row.size)
    const left = num(row.left)
    let progress = num(row.progress)
    if (progress == null && total > 0 && left != null) progress = Math.round(100 * (1 - left / total))
    return make(row, {
      key: str(row.download_id || row.id) || `dl-${i}`,
      title: str(row.title || row.name),
      line: str(row.eta),
      poster: str(row.poster),
      state: str(row.status || row.phase || (row.problem ? 'problem' : '')),
      progress,
      url: str(row.open_url),
      app: str(row.source || row.open_app),
    })
  })
}

/** Items for the now-playing looks, from the media servers' sessions. */
export function playingItems(playing) {
  return (playing || []).map((row, i) =>
    make(row, {
      key: `play-${i}`,
      title: str(row.title),
      line: [str(row.detail), str(row.user)].filter(Boolean).join(' · '),
      poster: str(row.poster),
      url: str(row.url),
      app: str(row.source),
      state: row.paused ? 'paused' : 'playing',
      progress: num(row.progress),
    }),
  )
}

/**
 * Whether a new look has anything to show. `data` holds the adapter inputs: holyOnly, arrFeed, holyFeed,
 * snapshot (for trending, recent and downloads) and playing. System looks always show.
 */
export function lookHasContent(id, data = {}) {
  switch (id) {
    case 'newCarousel':
    case 'newBillboard':
    case 'newPosters':
    case 'newBanners':
    case 'newSpotlight':
      return newItems(data).length > 0
    case 'trendTop':
      return topItems(data.top?.movie).length > 0
    case 'trendTopTv':
      return topItems(data.top?.tv).length > 0
    case 'trendMosaic':
    case 'trendSpotlight':
      return trendingItems(data.trending).length > 0
    case 'reqPipeline':
    case 'reqTiles':
      return requestItems(data).length > 0
    case 'calWeek':
    case 'calTimeline':
    case 'calNext':
      return calendarItems(data).length > 0
    case 'dlPosters':
    case 'dlSpeed':
      return downloadItems(data.snapshot?.downloads).length > 0
    case 'playBackdrop':
      return playingItems(data.playing).length > 0
    case 'sysRing':
    case 'sysStats':
    case 'sysChecklist':
    case 'sysStrip':
      return true
    default:
      return false
  }
}

// Member adapters. Rows come from /api/media-discovery/* and are already limited to the member's own account.

function memberRow(row, key, fields) {
  return make(row, { key, ...fields })
}

/** Newly available titles on the member's media server. */
export function memberNewItems(rows) {
  return (rows || []).map((row, i) =>
    memberRow(row, `member-new-${i}`, {
      title: str(row.title),
      line: str(row.detail || row.year),
      poster: str(row.poster),
      backdrop: str(row.backdrop),
      date: str(row.when || row.added),
      url: str(row.url),
    }),
  )
}

/** Trending titles, from the member's trending list. */
export function memberTrendingItems(rows) {
  return (rows || []).map((row, i) =>
    memberRow(row, `member-trend-${i}`, {
      title: str(row.title),
      line: str(row.detail || row.year),
      poster: str(row.poster),
      backdrop: str(row.backdrop),
      url: str(row.url),
    }),
  )
}

/** The member's top ten films or series: rows from /api/media-discovery/trending/top, already limited to the member's library. */
export function memberTopItems(rows) {
  return (rows || []).map((row, i) =>
    memberRow(row, `member-top-${row.mediaType}-${row.mediaId ?? i}`, {
      title: str(row.title),
      line: str(row.detail || row.year),
      poster: str(row.poster),
      backdrop: str(row.backdrop),
      inLibrary: !!(row.available || row.partiallyAvailable),
      topList: true,
    }),
  )
}

/** The member's own requests and their status. Declined requests are dropped, so they never read as Requested. */
export function memberRequestItems(rows) {
  return (rows || [])
    .filter((row) => row?.status !== 'declined')
    .map((row, i) =>
    memberRow(row, str(row.id) || `member-req-${i}`, {
      title: str(row.title),
      poster: str(row.poster),
      state: str(row.status),
      line: str(row.status),
      date: str(row.createdAt),
    }),
  )
}

/** Upcoming releases for the member, soonest first. `now` is optional and defaults to the current time. */
export function memberCalendarItems(rows, now = Date.now()) {
  return (rows || [])
    .map((row, i) => ({ row, i, when: Date.parse(row.when) }))
    .filter(({ when }) => Number.isFinite(when) && when >= now - DAY)
    .sort((a, b) => a.when - b.when)
    .map(({ row, i }) =>
      memberRow(row, `member-cal-${i}`, {
        title: str(row.title),
        line: str(row.detail || row.kind),
        date: str(row.when),
        state: row.available ? 'available' : '',
      }),
    )
}
