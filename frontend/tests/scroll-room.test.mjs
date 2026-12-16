import { test } from 'node:test'
import assert from 'node:assert/strict'
import { nearEnd } from '../src/scrollRoom.js'

// A row that scrolls sideways has no height left to scroll: judging it by height would load every week at once.
const row = {
  scrollWidth: 3000,
  clientWidth: 900,
  scrollLeft: 0,
  scrollHeight: 200,
  clientHeight: 200,
  scrollTop: 0,
}

test('a row is judged by its width', () => {
  assert.equal(nearEnd(row, true), false)
  assert.equal(nearEnd({ ...row, scrollLeft: 1500 }, true), true)
})

test('a list is judged by its height', () => {
  assert.equal(nearEnd(row, false), true)
  assert.equal(nearEnd({ ...row, scrollHeight: 900 }, false), false)
})
