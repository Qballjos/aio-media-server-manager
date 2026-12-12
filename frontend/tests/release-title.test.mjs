import { test } from 'node:test'
import assert from 'node:assert/strict'
import { cleanReleaseTitle } from '../src/releaseTitle.js'

test('release-group brackets and quality tags are dropped', () => {
  assert.equal(cleanReleaseTitle('[Erai-raws] Title - 01 [1080p]'), 'Title - 01')
  assert.equal(cleanReleaseTitle('[SubsPlease] Show Name - 12 [720p][HEVC]'), 'Show Name - 12')
  assert.equal(cleanReleaseTitle('Movie Name 2019 2160p WEB-DL DDP5.1'), 'Movie Name 2019')
})

test('the year and other parentheses stay in the title', () => {
  assert.equal(cleanReleaseTitle('[Group] Show Name (2024) - 03 [1080p]'), 'Show Name (2024) - 03')
})

test('a name with nothing left keeps the original text', () => {
  assert.equal(cleanReleaseTitle('[Group]'), '[Group]')
  assert.equal(cleanReleaseTitle('  Plain Title  '), 'Plain Title')
})

test('missing names give an empty title', () => {
  assert.equal(cleanReleaseTitle(undefined), '')
  assert.equal(cleanReleaseTitle(null), '')
})
