import { test } from 'node:test'
import assert from 'node:assert/strict'
import { RENAMED, WIDGETS, normalizeLayout } from '../src/homeGrid.js'
import { CATEGORIES, MEMBER_CATEGORIES } from '../src/homeLooks.js'
import { MEMBER_WIDGETS, memberLayoutFor } from '../src/memberHomeLayout.js'

const RETIRED_IDS = ['calTimeline', 'sysRing', 'sysStats', 'sysChecklist']

test('the retired widgets are gone from every registry', () => {
  for (const id of RETIRED_IDS) {
    assert.ok(!Object.hasOwn(WIDGETS, id), `${id} left in WIDGETS`)
    assert.ok(!Object.hasOwn(MEMBER_WIDGETS, id), `${id} left in MEMBER_WIDGETS`)
    const offered = [...CATEGORIES, ...MEMBER_CATEGORIES].flatMap((c) => c.entries.flatMap((e) => e.ids))
    assert.ok(!offered.includes(id), `${id} still offered`)
  }
})

test('every replacement exists in WIDGETS', () => {
  for (const [old, target] of Object.entries(RENAMED)) {
    assert.ok(Object.hasOwn(WIDGETS, target), `${old} -> ${target}`)
  }
})

test('an old admin layout migrates each retired widget to its replacement, with the replacement size limits', () => {
  const saved = [
    { id: 'calTimeline', x: 0, y: 0, w: 12, h: 9 },
    { id: 'sysRing', x: 0, y: 9, w: 12, h: 9 },
    { id: 'sysStats', x: 0, y: 18, w: 12, h: 9 },
    { id: 'sysChecklist', x: 0, y: 27, w: 12, h: 1 },
    { id: 'greeting', x: 0, y: 40, w: 12, h: 1 },
  ]
  const out = normalizeLayout(saved, 'desktop')
  const byId = Object.fromEntries(out.map((item) => [item.id, item]))
  assert.deepEqual(Object.keys(byId).sort(), ['attention', 'calWeek', 'greeting', 'server', 'storage'])
  assert.deepEqual([byId.calWeek.w, byId.calWeek.h], [12, 6], 'calWeek capped at its max')
  assert.deepEqual([byId.storage.w, byId.storage.h], [12, 4], 'storage capped at its max')
  assert.deepEqual([byId.server.w, byId.server.h], [8, 4], 'server capped at its max')
  assert.deepEqual([byId.attention.w, byId.attention.h], [12, 2], 'attention min height applied')
  assert.equal(out.some((item) => item.id === 'sysRing'), false)
})

test('duplicate replacements collapse to the first saved widget', () => {
  const saved = [
    { id: 'storage', x: 0, y: 0, w: 4, h: 2 },
    { id: 'sysRing', x: 4, y: 0, w: 8, h: 3 },
  ]
  const out = normalizeLayout(saved, 'desktop')
  assert.equal(out.filter((item) => item.id === 'storage').length, 1)
  assert.deepEqual([out[0].x, out[0].y, out[0].w, out[0].h], [0, 0, 4, 2])
})

test('a retired widget keeps its place when nothing is in the way', () => {
  const out = normalizeLayout([{ id: 'sysStats', x: 4, y: 3, w: 4, h: 3 }], 'tablet')
  assert.deepEqual(out, [{ id: 'server', x: 4, y: 3, w: 4, h: 3 }])
})

test('an old member layout migrates calTimeline to Week strip and drops admin-only replacements', () => {
  const saved = [
    { id: 'greeting', x: 0, y: 0, w: 6, h: 1 },
    { id: 'calTimeline', x: 0, y: 1, w: 6, h: 4 },
    { id: 'sysRing', x: 6, y: 1, w: 6, h: 3 },
    { id: 'sysChecklist', x: 0, y: 5, w: 4, h: 3 },
  ]
  const layout = memberLayoutFor({ desktop: saved, greetingAdded: true }, 'desktop')
  const ids = layout.map((item) => item.id)
  assert.deepEqual(ids, ['greeting', 'calWeek'])
  const week = layout.find((item) => item.id === 'calWeek')
  assert.deepEqual([week.x, week.y, week.w, week.h], [0, 1, 6, 4])
})

test('a member layout with only the retired ids gets the default layout with the greeting first', () => {
  const layout = memberLayoutFor({ tablet: [{ id: 'sysStats', x: 0, y: 0, w: 4, h: 3 }] }, 'tablet')
  assert.equal(layout[0].id, 'greeting')
  assert.ok(!layout.some((item) => item.id === 'server'), 'server is admin-only, not a member widget')
})

test('each entry label matches the widget label in every source it renders', () => {
  for (const [registry, categories] of [
    [WIDGETS, CATEGORIES],
    [MEMBER_WIDGETS, MEMBER_CATEGORIES],
  ]) {
    for (const category of categories) {
      for (const entry of category.entries) {
        for (const id of entry.ids) {
          assert.equal(registry[id].label, entry.label, `${id} label in ${category.id}`)
        }
      }
    }
  }
})

test('the shared looks carry one label: trending, arr and HolyArrs alternatives', () => {
  assert.equal(WIDGETS.trending.label, WIDGETS.arrtrending.label)
  assert.equal(WIDGETS.arrnew.label, WIDGETS.holynew.label)
  assert.equal(WIDGETS.arrasks.label, WIDGETS.holyasks.label)
  assert.equal(WIDGETS.arrsoon.label, WIDGETS.holysoon.label)
  assert.equal(WIDGETS.calNext.label, 'Upcoming')
})
