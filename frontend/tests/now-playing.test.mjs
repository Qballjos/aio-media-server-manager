import { test } from 'node:test'
import assert from 'node:assert/strict'
import { clock, locationText, playBadge } from '../src/nowPlaying.js'

const key = (k) => k

test('the badge names how the stream is served', () => {
  assert.equal(playBadge({ method: 'transcode', hardware: true }), 'Transcode · hardware')
  assert.equal(playBadge({ method: 'transcode', hardware: false }), 'Transcode · software')
  assert.equal(playBadge({ method: 'transcode', hardware: null }), 'Transcoding')
  assert.equal(playBadge({ method: 'direct_stream' }), 'Direct stream')
  assert.equal(playBadge({ method: 'direct_play' }), 'Direct play')
})

test('times read as m:ss and h:mm:ss', () => {
  assert.equal(clock(317), '5:17')
  assert.equal(clock(7722), '2:08:42')
  assert.equal(clock(-4), '0:00')
})

test('location shows home, or the city and address of a remote viewer', () => {
  assert.equal(locationText({ location: 'home' }, key), 'At home')
  assert.equal(
    locationText({ location: 'remote', place: 'Utrecht, Netherlands', ip: '8.8.8.8' }, key),
    'Utrecht, Netherlands · 8.8.8.8',
  )
  assert.equal(locationText({ location: 'remote', place: '', ip: '8.8.8.8' }, key), 'Remote · 8.8.8.8')
  assert.equal(locationText({ location: '' }, key), '')
})
