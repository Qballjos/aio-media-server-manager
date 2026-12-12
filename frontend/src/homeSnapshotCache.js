/**
 * Last good Home responses, so returning to Home (or reloading it) renders at once while the
 * fresh ones load. Kept per signed-in user: a change of user or a sign-out clears memory and
 * sessionStorage. Secret-looking keys are never written to storage.
 */
export const homeSnapshotCache = { snapshot: null, netHistory: [], scope: '' }

/** Feeds that are cached; downloads are live and never cached. */
export const HOME_FEEDS = ['snapshot', 'holyarrs', 'arrs', 'trending-top']

const STORAGE_PREFIX = 'amm.home.'
const SECRET_KEY = /api[_-]?key|token|secret|password|csrf|cookie/i
const FEED_TIMEOUT_MS = 10000
let feeds = {}

const PARTIAL_RETRIES = 8

function storage() {
  try {
    return typeof sessionStorage !== 'undefined' ? sessionStorage : null
  } catch (_) {
    return null
  }
}

function keyFor(scope, name) {
  return `${STORAGE_PREFIX}${encodeURIComponent(scope)}.${name}`
}

function withoutSecrets(value) {
  if (Array.isArray(value)) return value.map(withoutSecrets)
  if (!value || typeof value !== 'object') return value
  return Object.fromEntries(
    Object.entries(value)
      .filter(([key]) => !SECRET_KEY.test(key))
      .map(([key, item]) => [key, withoutSecrets(item)]),
  )
}

/** Drop every cached feed, in memory and in sessionStorage. */
export function clearHomeCache() {
  const store = storage()
  if (store) {
    for (let i = store.length - 1; i >= 0; i--) {
      const key = store.key(i)
      if (key?.startsWith(STORAGE_PREFIX)) store.removeItem(key)
    }
  }
  feeds = {}
  homeSnapshotCache.snapshot = null
  homeSnapshotCache.netHistory = []
  homeSnapshotCache.scope = ''
}

/** Switch the cache to another user (or to nobody with ''); anything from the previous scope is cleared first. */
export function setHomeCacheScope(scope) {
  const next = String(scope || '')
  if (next === homeSnapshotCache.scope) return
  clearHomeCache()
  homeSnapshotCache.scope = next
  if (!next) return
  const store = storage()
  for (const name of HOME_FEEDS) {
    try {
      const raw = store?.getItem(keyFor(next, name))
      if (raw) feeds[name] = JSON.parse(raw)
    } catch (_) {
      /* a damaged entry is simply not used */
    }
  }
  if (feeds.snapshot) homeSnapshotCache.snapshot = feeds.snapshot
}

/** The last good response of one feed for the current user, or null. */
export function readHomeFeed(name) {
  return feeds[name] ?? null
}

/** Remember a good response in memory, and in sessionStorage once a user is in scope. */
export function writeHomeFeed(name, data) {
  if (!data) return
  const value = name === 'snapshot' ? { ...data, downloads: [] } : data
  feeds[name] = value
  if (name === 'snapshot') homeSnapshotCache.snapshot = value
  if (!homeSnapshotCache.scope) return
  try {
    storage()?.setItem(keyFor(homeSnapshotCache.scope, name), JSON.stringify(withoutSecrets(value)))
  } catch (_) {
    /* storage full or blocked: memory still has it */
  }
}

/** An AbortSignal that gives a Home request ~10 seconds before it is given up. */
export function feedSignal(ms = FEED_TIMEOUT_MS) {
  if (typeof AbortSignal !== 'undefined' && typeof AbortSignal.timeout === 'function') {
    return AbortSignal.timeout(ms)
  }
  const controller = new AbortController()
  setTimeout(() => controller.abort(), ms)
  return controller.signal
}

/**
 * Delay before re-fetching a partial snapshot (the server is still collecting
 * widgets), or null to fall back to the regular poll.
 */
export function partialRetryDelay(attempt) {
  if (attempt >= PARTIAL_RETRIES) return null
  return Math.min(800 * 2 ** attempt, 5000)
}
