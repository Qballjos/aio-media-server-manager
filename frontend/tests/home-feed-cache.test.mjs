import assert from 'node:assert/strict'
import test from 'node:test'
import {
  clearHomeCache,
  homeSnapshotCache,
  readHomeFeed,
  setHomeCacheScope,
  writeHomeFeed,
} from '../src/homeSnapshotCache.js'

function memoryStorage() {
  const data = new Map()
  return {
    get length() {
      return data.size
    },
    key: (i) => [...data.keys()][i] ?? null,
    getItem: (k) => (data.has(k) ? data.get(k) : null),
    setItem: (k, v) => data.set(k, String(v)),
    removeItem: (k) => data.delete(k),
    keys: () => [...data.keys()],
  }
}

test('Home feeds are kept per user and cleared on user change and sign-out', () => {
  globalThis.sessionStorage = memoryStorage()
  clearHomeCache()
  setHomeCacheScope('alice')
  writeHomeFeed('holyarrs', { new: [{ name: 'Dune' }] })
  writeHomeFeed('snapshot', { apps: [{ name: 'holyarrs' }], downloads: [{ id: 1 }] })
  assert.deepEqual(readHomeFeed('holyarrs'), { new: [{ name: 'Dune' }] })
  assert.equal(homeSnapshotCache.snapshot.downloads.length, 0, 'downloads are never cached')
  assert.ok(globalThis.sessionStorage.keys().some((k) => k.includes('alice')))

  // Another user on the same tab must not see Alice's feeds.
  setHomeCacheScope('bob')
  assert.equal(readHomeFeed('holyarrs'), null)
  assert.equal(homeSnapshotCache.snapshot, null)
  assert.equal(globalThis.sessionStorage.keys().filter((k) => k.includes('alice')).length, 0)

  // Back to Alice: her feeds reload from sessionStorage.
  writeHomeFeed('arrs', { new: [{ name: 'Severance' }] })
  setHomeCacheScope('alice')
  assert.equal(readHomeFeed('arrs'), null, 'Bob cleared the previous scope')

  clearHomeCache()
  assert.equal(readHomeFeed('holyarrs'), null)
  assert.equal(globalThis.sessionStorage.keys().length, 0, 'sign-out leaves nothing behind')
  assert.equal(homeSnapshotCache.scope, '')
})

test('secrets are never written to sessionStorage', () => {
  globalThis.sessionStorage = memoryStorage()
  clearHomeCache()
  setHomeCacheScope('carol')
  writeHomeFeed('holyarrs', { available: true, api_key: 'abc', nested: { token: 'x', title: 'Ok' } })
  const raw = globalThis.sessionStorage.getItem([...globalThis.sessionStorage.keys()][0])
  assert.ok(!raw.includes('abc') && !raw.includes('"token"'))
  assert.ok(raw.includes('Ok'))
  // Memory keeps the response for the page itself.
  assert.equal(readHomeFeed('holyarrs').api_key, 'abc')
  clearHomeCache()
})

test('without a signed-in user nothing is written to storage', () => {
  globalThis.sessionStorage = memoryStorage()
  clearHomeCache()
  writeHomeFeed('arrs', { new: [] })
  assert.equal(globalThis.sessionStorage.length, 0)
  clearHomeCache()
})
