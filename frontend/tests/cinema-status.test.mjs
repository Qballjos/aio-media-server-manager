import { test } from 'node:test'
import assert from 'node:assert/strict'
import { ref } from 'vue'
import { cinemaStatus } from '../src/cinemaStatus.js'
import { useHomeStatus } from '../src/composables/useHomeStatus.js'

const apps = [{ state: 'running' }, { state: 'running' }, { state: 'stopped' }]

test('counts the running apps', () => {
  const { up, total } = cinemaStatus({ apps })
  assert.deepEqual({ up, total }, { up: 2, total: 3 })
})

test('nothing playing and unknown storage give no tile data', () => {
  const status = cinemaStatus({ playing: [], storage: [], downloads: [], apps: [] })
  assert.equal(status.playing, null)
  assert.equal(status.free, null)
  assert.equal(status.downloads, 0)
})

test('the first stream and the fullest volume are shown', () => {
  const status = cinemaStatus({
    playing: [{ title: 'A' }, { title: 'B' }],
    storage: [{ free: 10, percent: 91 }, { free: 500, percent: 40 }],
    downloads: [{}, {}],
  })
  assert.equal(status.playing.title, 'A')
  assert.equal(status.more, 1)
  assert.deepEqual(status.free, { bytes: 10, percent: 91 })
  assert.equal(status.downloads, 2)
})

test('status is asked for in Cinema without a status widget', async () => {
  const asked = []
  const run = (always) =>
    useHomeStatus({
      snapshot: ref({}),
      gridLayout: ref([]),
      formatSpeed: () => '',
      always: ref(always),
      apiRequest: async (url) => (asked.push(url), { ok: false }),
    }).loadStatus()
  await run(false)
  assert.deepEqual(asked, [])
  await run(true)
  assert.deepEqual(asked, ['/api/homepage/status'])
})
