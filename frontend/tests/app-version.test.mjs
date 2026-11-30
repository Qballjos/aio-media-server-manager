import test from 'node:test'
import assert from 'node:assert/strict'
import { createVersionTracker, versionKey } from '../src/appVersion.js'

test('the first build seen is the baseline and a different build is newer', () => {
  const isNewer = createVersionTracker()
  assert.equal(isNewer({ version: '0.4.1-nightly', git_sha: '4447950' }), false)
  assert.equal(isNewer({ version: '0.4.1-nightly', git_sha: '4447950' }), false)
  assert.equal(isNewer({ version: '0.4.1-nightly', git_sha: '78df446' }), true)
})

test('a restarting manager does not count as a new version', () => {
  const isNewer = createVersionTracker()
  assert.equal(isNewer(null), false)
  assert.equal(isNewer({ version: '0.4.1', git_sha: 'a' }), false) // becomes the baseline
  assert.equal(isNewer(null), false)
  assert.equal(isNewer({ status: 'ok' }), false)
  assert.equal(versionKey({ version: '0.4.1' }), '0.4.1@')
})
