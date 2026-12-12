import { computed, ref } from 'vue'
import { apiJson } from '../api.js'

// Paging for Home's looks. Each feed type (new, requests, upcoming) keeps the snapshot's first page as the seed and
// fetches later pages when a look asks for more. Rows are de-duplicated, concurrent asks share one request, a failed
// page is tried again on the next ask, and an empty or last page ends the feed. Trending pages go through the
// Trending rails' own pager in useHomeRails, so the shared filter applies to them too.

const MEMBER_CALENDAR_PAGES = 13 // four-week windows, like the agenda's later pages

/** Same row, same key: a title that two pages both carry is shown once. */
export function lookRowKey(row) {
  return JSON.stringify([
    row.id ?? null,
    row.title_id ?? null,
    row.kind ?? null,
    row.name ?? row.title ?? null,
    row.season ?? null,
    row.episode ?? null,
    row.date ?? row.when ?? null,
    row.href ?? null,
  ])
}

/** The seed plus the extra pages, de-duplicated; `more()` asks for the next page and resolves to whether rows arrived. */
export function pagedRows({ seed, firstPage, fetchPage, keyOf = lookRowKey, maxPages = 500 }) {
  const extra = ref([])
  let page = firstPage
  let done = false
  let busy = null
  const rows = computed(() => {
    const seen = new Set()
    return [...(seed.value || []), ...extra.value].filter((row) => {
      const key = keyOf(row)
      if (seen.has(key)) return false
      seen.add(key)
      return true
    })
  })
  function more() {
    if (done) return Promise.resolve(false)
    if (!busy) {
      busy = (async () => {
        try {
          const next = await fetchPage(page + 1)
          if (!next) return false
          page += 1
          extra.value = [...extra.value, ...next.items]
          done = next.done || !next.items.length || page >= maxPages
          return true
        } catch (_) {
          return false
        } finally {
          busy = null
        }
      })()
    }
    return busy
  }
  return { rows, more }
}

/** One page of a paged endpoint, or null when it failed (the next ask tries it again). */
async function fetchFeed(path, { mapRow = (row) => row, isDone }) {
  const { res, data } = await apiJson(path)
  if (!res.ok || !data || data.error) return null
  return { items: (data.items || []).map(mapRow), done: isDone(data) }
}

const doneFlag = (data) => !!data.done
const noMoreFlag = (data) => data.has_more !== true

/** Member rows: the same mapping the member loaders in MediaDiscovery use for page 1. */
export function memberRecentRow(item) {
  return { ...item, poster: `/api/media-discovery/recent/art/${encodeURIComponent(item.id)}` }
}

export function memberRequestRow(item) {
  return { ...item, status: item.available ? 'available' : item.status === 'pending' ? 'asked' : item.status }
}

function localIsoDate(date) {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`
}

/**
 * New looks. `seed` is page 1 (the snapshot); source 'arr' is Sonarr and Radarr imports, 'holy' HolyArrs arrivals and
 * 'member' the member's recent titles from /api/media-discovery/recent.
 */
export function useNewLooks(seed, source) {
  const paths = {
    arr: (page) => `/api/homepage/arrs/new?page=${page}`,
    holy: (page) => `/api/homepage/holyarrs/new?page=${page}`,
    member: (page) => `/api/media-discovery/recent?page=${page}`,
  }
  return pagedRows({
    seed,
    firstPage: 1,
    fetchPage: (page) =>
      fetchFeed(paths[source](page), {
        mapRow: source === 'member' ? memberRecentRow : undefined,
        isDone: source === 'member' ? noMoreFlag : doneFlag,
      }),
  })
}

/** Request looks: Seerr requests for the admin ('arr' Sonarr/Radarr/Seerr, 'holy' HolyArrs) or the member's own requests. */
export function useRequestLooks(seed, source) {
  const paths = {
    arr: (page) => `/api/homepage/arrs/asks?page=${page}`,
    holy: (page) => `/api/homepage/holyarrs/asks?page=${page}`,
    member: (page) => `/api/media-discovery/requests?page=${page}`,
  }
  return pagedRows({
    seed,
    firstPage: 1,
    fetchPage: (page) =>
      fetchFeed(paths[source](page), {
        mapRow: source === 'member' ? memberRequestRow : undefined,
        isDone: source === 'member' ? noMoreFlag : doneFlag,
      }),
  })
}

/**
 * Upcoming looks. Admin feeds page forward in two-week windows ('arr' seeds at window 0, 'holy' at window 1, as the
 * snapshots do). 'member' moves the four-week calendar window on from today.
 */
export function useUpcomingLooks(seed, source, now = new Date()) {
  if (source === 'member') {
    const today = new Date(now.getFullYear(), now.getMonth(), now.getDate())
    return pagedRows({
      seed,
      firstPage: 1,
      maxPages: MEMBER_CALENDAR_PAGES,
      fetchPage: (page) => {
        const start = new Date(today)
        start.setDate(start.getDate() + 28 * (page - 1))
        return fetchFeed(`/api/media-discovery/calendar?start=${localIsoDate(start)}&days=28`, {
          mapRow: (row) => row,
          isDone: (data) => !(data.items || []).length,
        })
      },
    })
  }
  const paths = {
    arr: (page) => `/api/homepage/arrs/soon?page=${page}`,
    holy: (page) => `/api/homepage/holyarrs/soon?page=${page}`,
  }
  return pagedRows({
    seed,
    firstPage: source === 'holy' ? 1 : 0,
    fetchPage: (page) => fetchFeed(paths[source](page), { isDone: doneFlag }),
  })
}
