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

test('topPairFit sizes rank and poster from the height of the box', () => {
  assert.deepEqual(topPairFit(620, 300), { h: 284, num: 0.46 * 284 })
  assert.equal(topPairFit(2000, 600).num, 144) // the number stops growing
  assert.equal(topPairFit(150, 600).h, 180) // a narrow box limits the poster by its width
  assert.equal(topPairFit(0, 300), null)
})
