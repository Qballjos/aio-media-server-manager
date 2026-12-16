import { useHomeCalendar } from '../src/composables/useHomeCalendar.js'
import { useHomeDownloads } from '../src/composables/useHomeDownloads.js'
import { useHomeRequests } from '../src/composables/useHomeRequests.js'
import { useHomeSearch } from '../src/composables/useHomeSearch.js'
import { useHomeStatus } from '../src/composables/useHomeStatus.js'
import { restoreIds, withoutIds } from '../src/cinemaLayout.js'
import { reusableTemplate } from '../src/composables/reusableTemplate.js'
import { useHomeRails } from '../src/composables/useHomeRails.js'
import { useNewLooks, useRequestLooks, useUpcomingLooks } from '../src/composables/useLookFeeds.js'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'
import { computed, reactive, ref } from 'vue'
import {
  clearHomeCache,
  feedSignal,
  homeSnapshotCache,
  partialRetryDelay,
  readHomeFeed,
  setHomeCacheScope,
  writeHomeFeed,
} from '../src/homeSnapshotCache.js'
import { t } from '../src/i18n/index.js'
import * as homeLayout from '../src/homeLayout.js'

function panel(apiRequest, timers) {
  const source = readFileSync(new URL('../src/HomepagePanel.vue', import.meta.url), 'utf8')
  const script = source
    .match(/<script setup>([\s\S]*?)<\/script>/)[1]
    .replace(/^import\s[^']*'[^']*'\n/gm, '')
  return runInNewContext(`${script}\n;({snapshot, loading, widgetsPending, loadSnapshot})`, {
    computed,
    reactive,
    ref,
    apiRequest,
    useHomeCalendar,
    useHomeDownloads,
    useHomeRails,
    useNewLooks,
    useRequestLooks,
    useUpcomingLooks,
    useHomeRequests,
    useHomeSearch,
    useHomeStatus,
    restoreIds,
    withoutIds,
    reusableTemplate,
    uiStyle: ref('glass'),
    useCinemaTitles: () => ({ items: ref(null) }),
    homeSnapshotCache,
    partialRetryDelay,
    clearHomeCache,
    feedSignal,
    readHomeFeed,
    setHomeCacheScope,
    writeHomeFeed,
    t,
    ...homeLayout,
    readJson: async (response) => response.data,
    defineEmits: () => () => {},
    defineProps: () => ({}),
    useRoute: () => ({ query: {} }),
    appWebUrl: () => 'http://localhost:5055',
    onMounted: () => {},
    onUnmounted: () => {},
    watch: () => {},
    setTimeout: (fn, delay) => {
      timers.push({ fn, delay })
      return timers.length
    },
    clearTimeout: () => {},
  })
}

test('partial snapshots are re-fetched quickly with a short, bounded back-off', () => {
  const delays = [0, 1, 2, 3, 4, 5].map(partialRetryDelay)
  assert.deepEqual(delays.slice(0, 5), [800, 1600, 3200, 5000, 5000])
  assert.equal(partialRetryDelay(8), null)
})

test('home shows the cached snapshot at once and refetches a partial one without waiting for the poll', async () => {
  homeSnapshotCache.snapshot = null
  const timers = []
  let partial = true
  const first = panel(
    async () => ({ ok: true, data: { apps: [{ name: 'seerr', state: 'running' }], partial } }),
    timers,
  )
  assert.equal(first.loading.value, true)
  await first.loadSnapshot()
  assert.equal(first.loading.value, false)
  assert.equal(first.widgetsPending.value, true)
  assert.equal(timers.length, 1)
  assert.equal(timers[0].delay, 800)

  partial = false
  await timers[0].fn()
  assert.equal(first.widgetsPending.value, false)
  assert.equal(timers.length, 1)

  // Coming back to Home later: the last snapshot renders immediately.
  const again = panel(async () => ({ ok: true, data: { apps: [] } }), [])
  assert.equal(again.loading.value, false)
  assert.equal(again.snapshot.value.apps[0].name, 'seerr')
})

test('home asks again at once when the server answered with old data', async () => {
  homeSnapshotCache.snapshot = null
  const timers = []
  let stale = true
  const home = panel(async () => ({ ok: true, data: { apps: [], stale } }), timers)
  await home.loadSnapshot()
  assert.equal(timers.length, 1)
  assert.equal(timers[0].delay, 800)

  stale = false
  await timers[0].fn()
  assert.equal(timers.length, 1)
})

test('recently added series tiles show the episode code under the series name', () => {
  const { recentDetail } = useHomeRails({
    snapshot: ref({ trending: [], recent: [] }),
    withPublicUrls: (x) => x,
    mediaTypeMatches: () => true,
  })
  const single = { detail: 'S02E05 The Hunt', seasonNumber: 2, episodeFrom: 5, episodeTo: 5 }
  assert.equal(recentDetail(single), 'S02E05')
  assert.equal(recentDetail(single, true), 'S02E05 The Hunt')
  assert.equal(
    recentDetail({
      detail: 'Season 01 · 3 episodes',
      seasonNumber: 1,
      episodeCount: 3,
      episodeFrom: 4,
      episodeTo: 6,
    }),
    'S01E04–E06',
  )
  assert.equal(recentDetail({ detail: 'Season 01', seasonNumber: 1 }), 'S01')
})

test('a widget keeps its skeleton while the first snapshot request is in flight, however long it takes', async () => {
  homeSnapshotCache.snapshot = null
  let respond
  const home = panel(() => new Promise((resolve) => (respond = resolve)), [])
  const pending = home.loadSnapshot()
  assert.equal(home.loading.value, true)
  assert.equal(home.widgetsPending.value, true)
  respond({ ok: true, data: { apps: [{ name: 'seerr', state: 'running' }] } })
  await pending
  assert.equal(home.loading.value, false)
  assert.equal(home.widgetsPending.value, false)
})

test('an error or a timed-out request ends the wait, so widgets show their empty state', async () => {
  homeSnapshotCache.snapshot = null
  let partial = true
  let fail = false
  const timers = []
  const home = panel(async () => {
    if (fail) throw new Error('The operation was aborted due to timeout')
    return { ok: true, data: { apps: [], partial } }
  }, timers)
  await home.loadSnapshot()
  assert.equal(home.widgetsPending.value, true)

  fail = true
  await timers[0].fn()
  assert.equal(home.loading.value, false)
  assert.equal(home.widgetsPending.value, false)
})

test('the home page has no fixed cutoff that forces the loading state off', () => {
  const source = readFileSync(new URL('../src/HomepagePanel.vue', import.meta.url), 'utf8')
  assert.doesNotMatch(source, /FEED_WAIT_MS|feedWaitOver|feedWaitTimer|4000/)
})
