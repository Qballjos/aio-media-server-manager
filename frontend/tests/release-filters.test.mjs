import test from 'node:test'
import assert from 'node:assert/strict'
import { emptyFilters, filterReleases, resolutionOf } from '../src/releaseFilters.js'

const GB = 1024 ** 3
const rows = [
  { title: 'A 2160p', protocol: 'torrent', seeders: 3, size: 20 * GB, age: 40, indexer: 'x' },
  { title: 'B.1080p.WEB', protocol: 'torrent', seeders: 80, size: 4 * GB, age: 2, indexer: 'y' },
  { title: 'C 720p', protocol: 'usenet', seeders: null, size: null, age: null, indexer: 'x' },
]
const titles = (filters, sort) => filterReleases(rows, { ...emptyFilters(), ...filters }, sort).map((r) => r.title[0])

test('resolution is read from the release name', () => {
  assert.deepEqual(['Film.UHD.BluRay', 'x [1080P]', 'Year 1080', ''].map(resolutionOf), ['2160p', '1080p', '', ''])
})

test('filters and sorting work on the returned releases', () => {
  assert.deepEqual(titles({}), ['B', 'A', 'C'])
  assert.deepEqual(titles({}, 'largest'), ['A', 'B', 'C'])
  assert.deepEqual(titles({}, 'newest'), ['B', 'A', 'C'])
  assert.deepEqual(titles({ seeders: 10 }), ['B', 'C'])
  assert.deepEqual(titles({ size: 'medium' }), ['B'])
  assert.deepEqual(titles({ age: 7 }), ['B'])
  assert.deepEqual(titles({ indexer: 'x', protocol: 'torrent' }), ['A'])
})
