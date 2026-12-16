import assert from 'node:assert/strict'
import test from 'node:test'
import { hueFromPixels, shortestHue, shouldRoll } from '../src/picture.js'

const solid = (r, g, b) => new Uint8ClampedArray(Array.from({ length: 64 }, () => [r, g, b, 255]).flat())

test('red and blue pictures give their own hue', () => {
  assert.ok(Math.abs(hueFromPixels(solid(255, 0, 0)) - 29) <= 8)
  assert.ok(Math.abs(hueFromPixels(solid(0, 0, 255)) - 264) <= 8)
})
test('black and white has no hue', () => {
  assert.equal(hueFromPixels(solid(128, 128, 128)), null)
  assert.equal(hueFromPixels(solid(0, 0, 0)), null)
})
test('the hue turns the short way', () => {
  assert.equal(shortestHue(350, 10), 370)
  assert.equal(shortestHue(10, 350), -10)
  assert.equal(shortestHue(730, 20), 740)
})
test('rolling stops for one title, reduced motion, a hidden tab and a held header', () => {
  const on = { count: 6, reducedMotion: false, hidden: false, held: false }
  assert.equal(shouldRoll(on), true)
  for (const off of [{ count: 1 }, { reducedMotion: true }, { hidden: true }, { held: true }])
    assert.equal(shouldRoll({ ...on, ...off }), false, JSON.stringify(off))
})
