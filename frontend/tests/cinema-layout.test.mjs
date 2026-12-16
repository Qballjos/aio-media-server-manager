import { test } from 'node:test'
import assert from 'node:assert/strict'
import { restoreIds, withoutIds } from '../src/cinemaLayout.js'

const HEADER = ['greeting', 'searchbar']
const saved = [
  { id: 'greeting', x: 0, y: 0, w: 6, h: 1 },
  { id: 'searchbar', x: 6, y: 0, w: 6, h: 1 },
  { id: 'arrsoon', x: 0, y: 1, w: 5, h: 6 },
]

const overlaps = (layout) =>
  layout.flatMap((a, i) =>
    layout
      .slice(i + 1)
      .filter((b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h)
      .map((b) => `${a.id}/${b.id}`),
  )

test('greeting and search are skipped, then kept as they were', () => {
  const shown = withoutIds(saved, HEADER)
  assert.deepEqual(
    shown.map((i) => i.id),
    ['arrsoon'],
  )
  const back = restoreIds([{ ...shown[0], w: 8 }], saved, HEADER)
  assert.deepEqual(back.slice(0, 2), saved.slice(0, 2))
  assert.equal(back.find((i) => i.id === 'arrsoon').w, 8)
})

test('a widget moved to the top goes below the restored rows', () => {
  const back = restoreIds(
    [
      { id: 'arrsoon', x: 0, y: 0, w: 5, h: 6 },
      { id: 'recent', x: 0, y: 6, w: 12, h: 4 },
    ],
    saved,
    HEADER,
  )
  assert.deepEqual(overlaps(back), [])
  assert.equal(back.find((i) => i.id === 'arrsoon').y, 1)
  assert.equal(back.find((i) => i.id === 'recent').y, 7)
})

test('a widget beside a restored one keeps its row', () => {
  const only = [{ id: 'searchbar', x: 6, y: 0, w: 6, h: 1 }]
  const back = restoreIds([{ id: 'arrsoon', x: 0, y: 0, w: 5, h: 6 }], only, HEADER)
  assert.equal(back.find((i) => i.id === 'arrsoon').y, 0)
})

test('a layout without greeting or search is left as it is', () => {
  const next = [{ id: 'arrsoon', x: 0, y: 0, w: 5, h: 6 }]
  assert.deepEqual(restoreIds(next, next, HEADER), next)
})
