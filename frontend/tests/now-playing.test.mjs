import { test } from 'node:test'
import assert from 'node:assert/strict'
import { artwork, clock, facts, locationText, playBadge } from '../src/nowPlaying.js'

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

test('artwork falls back to the poster when the backdrop fails to load', () => {
  const row = { backdrop: '/b', poster: '/p' }
  assert.equal(artwork(row, {}), '/b')
  assert.equal(artwork(row, { '/b': true }), '/p')
  assert.equal(artwork(row, { '/b': true, '/p': true }), '')
})

test('the facts line keeps artist and album for music', () => {
  assert.equal(facts({ detail: 'Artist · Album', duration_seconds: 240 }), 'Artist · Album · 4m')
  assert.equal(facts({ detail: '2025', year: '2025', duration_seconds: 8040 }), '2025 · 2h 14m')
  assert.equal(facts({ detail: 'S03E03 · Chapter 3', episode: 'S03E03', episode_title: 'Chapter 3' }), 'S03E03 · Chapter 3')
})
