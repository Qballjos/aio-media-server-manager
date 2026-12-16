import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

// A widget scroller with vertical containment holds the wheel even when it has nothing to scroll,
// so the page cannot move while the pointer is over it. Keep containment sideways only.
for (const file of ['HomeLooksMedia.vue', 'HomeLooksStatus.vue', 'HomeLooksPlanned.vue', 'ArrAgenda.vue']) {
  test(`${file} passes up and down scrolling on to the page`, () => {
    const source = readFileSync(new URL(`../src/${file}`, import.meta.url), 'utf8')
    const values = [...source.matchAll(/overscroll-behavior(?:-y)?:\s*([^;]+);/g)].map((m) => m[1].trim())
    for (const value of values) assert.equal(value, 'contain auto')
  })
}
