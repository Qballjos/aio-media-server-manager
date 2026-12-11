import assert from 'node:assert/strict'
import test from 'node:test'
import { installProgressFor, progressState } from '../src/installProgress.js'

test('a download moves through the Download stage by its bytes', () => {
  assert.equal(installProgressFor({ status: 'installing', message: 'Downloading: 0.0 MB of 10.0 MB' }), 10)
  assert.equal(installProgressFor({ status: 'installing', message: 'Downloading: 5.0 MB of 10.0 MB' }), 30)
  assert.equal(installProgressFor({ status: 'installing', message: 'Downloading: 10.0 MB of 10.0 MB' }), 50)
})

test('setup steps stay in order and a finished job is 100', () => {
  const steps = ['Starting application', 'Waiting for application to respond', 'Configuring AIO login']
  const values = steps.map((message) => installProgressFor({ status: 'configuring', message }))
  assert.deepEqual(
    values,
    [...values].sort((a, b) => a - b),
  )
  assert.equal(installProgressFor({ status: 'started', message: '' }), 100)
})

test('job status maps to a progress state', () => {
  assert.equal(progressState('queued'), 'queued')
  assert.equal(progressState('configuring'), 'running')
  assert.equal(progressState('failed'), 'failed')
  assert.equal(progressState('started'), 'done')
})
