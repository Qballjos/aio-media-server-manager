import { test } from 'node:test'
import assert from 'node:assert/strict'
import { stackFit, tileGridFit, topPairFit } from '../src/homeTileFit.js'

test('tileGridFit fills the height with a whole number of rows', () => {
  const fit = tileGridFit(430, 300, { ideal: 150, gap: 8 })
  assert.equal(fit.rows, 2)
  assert.ok(Math.abs(fit.rows * fit.rowH + 8 * (fit.rows - 1) - 300) < 1e-6)
  assert.ok(Math.abs(fit.tileW - (fit.rowH * 2) / 3) < 1e-6)
  assert.ok(fit.cols * fit.tileW + 8 * (fit.cols - 1) <= 430 + 1e-6)
})

test('tileGridFit keeps at least one row and column in a small box', () => {
  const fit = tileGridFit(40, 40)
  assert.equal(fit.rows, 1)
  assert.equal(fit.cols, 1)
  assert.equal(tileGridFit(0, 300), null)
})

test('stackFit counts only the items that fit whole', () => {
  assert.equal(stackFit(100, 40, 0), 2)
  assert.equal(stackFit(100, 40, 10), 2)
  assert.equal(stackFit(50, 40, 0), 1)
  assert.equal(stackFit(30, 40, 0), 0)
  assert.equal(stackFit(-5, 40, 0), 0)
})

test('topPairFit clips the rail at whole pairs, so the next pair starts at the edge', () => {
  for (const [W, H] of [[480, 310], [360, 240], [900, 300]]) {
    const fit = topPairFit(W, H)
    assert.ok(fit, `fits ${W}x${H}`)
    assert.ok(fit.pairs >= 2)
    assert.ok(fit.clip <= W + 1e-6, 'clip inside the box')
    assert.ok(fit.h <= H - 16 + 1e-6, 'posters fit the height')
  }
  assert.equal(topPairFit(0, 300), null)
})
