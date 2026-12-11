import assert from 'node:assert/strict'
import test from 'node:test'
import { effectScope, nextTick, ref } from 'vue'
import { moveCalendarDayKey, useHomeCalendar } from '../src/composables/useHomeCalendar.js'
import { setLocale } from '../src/i18n/index.js'
import { regionLocale } from '../src/regionLocale.js'

test('calendar dates and times follow the region, whatever the dashboard language', async () => {
  const state = calendar()
  const region = regionLocale()
  try {
    for (const locale of ['en', 'nl', 'de', 'fr']) {
      await setLocale(locale)
      state.setCalView('month')
      const monday = new Date(2024, 0, 1)
      assert.equal(state.weekdayLabels.value[0], monday.toLocaleDateString(region, { weekday: 'short' }))
      assert.equal(
        state.formatEventTime('2026-11-12T14:30:00'),
        new Date('2026-11-12T14:30:00').toLocaleTimeString(region, {
          hour: '2-digit',
          minute: '2-digit',
        }),
      )
    }
  } finally {
    await setLocale('en')
    state.dispose()
  }
})

function calendar(items = [], wide = false, phone = false) {
  const scope = effectScope(),
    snapshot = ref({ calendar: items }),
    calendarWide = ref(wide),
    calendarPhone = ref(phone)
  const state = scope.run(() => useHomeCalendar({ snapshot, calendarWide, calendarPhone }))
  return { ...state, snapshot, calendarWide, calendarPhone, dispose: () => scope.stop() }
}

test('phones start on today and preserve a manually selected calendar view', async () => {
  const state = calendar([], false, true)
  try {
    assert.equal(state.calView.value, 'day')
    assert.equal(state.dayKey(state.calCursor.value), state.dayKey(new Date()))
    state.calendarPhone.value = false
    state.calendarWide.value = true
    await nextTick()
    assert.equal(state.calView.value, 'week')
    state.calendarPhone.value = true
    state.calendarWide.value = false
    await nextTick()
    assert.equal(state.calView.value, 'day')
    state.setCalView('list')
    state.calendarPhone.value = false
    await nextTick()
    assert.equal(state.calView.value, 'list')
  } finally {
    state.dispose()
  }
})

test('responsive default changes until the user explicitly selects a view', async () => {
  const state = calendar([], true)
  try {
    assert.equal(state.calView.value, 'week')
    state.calendarWide.value = false
    await nextTick()
    assert.equal(state.calView.value, 'list')
    state.setCalView('month')
    state.calendarWide.value = true
    await nextTick()
    assert.equal(state.calView.value, 'month')
  } finally {
    state.dispose()
  }
})

test('a group of episodes only links to the library when every episode is available', () => {
  const state = calendar()
  try {
    const rows = [1, 2].map((episode) => ({
      dt: new Date(2026, 10, 2, 12 + episode),
      item: {
        title: 'Test series',
        detail: `S01E0${episode}`,
        has_file: episode === 1,
        play_url: 'episode',
        series_play_url: 'series',
        milestones: [episode === 1 ? 'series-premiere' : 'season-finale'],
      },
    }))
    let grouped = state.groupSameDay(rows)
    assert.equal(grouped.length, 1)
    assert.equal(grouped[0].item.has_file, false)
    assert.deepEqual(grouped[0].item.milestones, ['series-premiere', 'season-finale'])
    rows[1].item.has_file = true
    grouped = state.groupSameDay(rows)
    assert.equal(grouped[0].item.has_file, true)
    assert.equal(grouped[0].item.play_url, 'series')
    assert.match(grouped[0].item.detail, /2 episodes/)
  } finally {
    state.dispose()
  }
})

test('month navigation crosses the year boundary and invalid dates are ignored', () => {
  const state = calendar([{ title: 'Invalid', when: 'invalid' }])
  try {
    state.setCalView('month')
    state.calCursor.value = new Date(2026, 11, 1)
    state.shiftCalendar(1)
    assert.equal(state.calCursor.value.getFullYear(), 2027)
    assert.equal(state.calCursor.value.getMonth(), 0)
    assert.equal(state.calendarDays.value.flatMap((day) => day.events).length, 0)
    assert.equal(state.parseWhen('invalid'), null)
    assert.equal(state.parseWhen('1793620800').getTime(), 1793620800000)
  } finally {
    state.dispose()
  }
})

test('downloaded calendar items prefer the media server and missing items use the automation app', () => {
  const state = calendar()
  try {
    assert.deepEqual(
      state.calendarTarget({
        has_file: true,
        play_app: 'jellyfin',
        play_url: 'watch',
        source: 'sonarr',
        url: 'manage',
      }),
      { app: 'jellyfin', url: 'watch' },
    )
    assert.deepEqual(state.calendarTarget({ has_file: false, source: 'sonarr', url: 'manage' }), {
      app: 'sonarr',
      url: 'manage',
    })
    assert.equal(state.calendarTarget({}), null)
  } finally {
    state.dispose()
  }
})

test('calendar stops requesting pages after the rolling three-month horizon', async () => {
  const state = calendar([], false, true)
  try {
    const today = new Date()
    const end = new Date(today.getFullYear(), today.getMonth() + 4, 0)
    end.setDate(Math.min(end.getDate(), today.getDate()))
    for (let n = 0; n < 100; n++) state.shiftCalendar(1)
    assert.deepEqual(state.calendarRange(), { start: state.dayKey(end), days: 1 })
    assert.equal(state.nextCalendarRange(), null)
    state.setCalView('month')
    await nextTick()
    assert.equal(state.nextCalendarRange(), null)
    const { start, days } = state.calendarRange()
    const last = new Date(`${start}T00:00:00`)
    last.setDate(last.getDate() + days - 1)
    assert.equal(state.dayKey(last), state.dayKey(end))
  } finally {
    state.dispose()
  }
})

test('keyboard moves days, weeks, week edges and periods', () => {
  // 2026-01-31 is a Saturday.
  const move = (key, action, view = 'month') => moveCalendarDayKey(key, action, view)
  assert.equal(move('2026-01-31', 'ArrowRight'), '2026-02-01')
  assert.equal(move('2026-03-01', 'ArrowLeft'), '2026-02-28')
  assert.equal(move('2026-01-31', 'ArrowDown'), '2026-02-07')
  assert.equal(move('2026-01-03', 'ArrowUp'), '2025-12-27')
  assert.equal(move('2026-01-31', 'Home'), '2026-01-26')
  assert.equal(move('2026-01-31', 'End'), '2026-02-01')
  assert.equal(move('2026-01-31', 'PageDown'), '2026-02-28')
  assert.equal(move('2024-03-31', 'PageUp'), '2024-02-29')
  assert.equal(move('2026-12-15', 'PageDown'), '2027-01-15')
  assert.equal(move('2026-01-31', 'PageDown', 'week'), '2026-02-07')
  assert.equal(move('2026-01-31', 'PageUp', 'week'), '2026-01-24')
  assert.equal(move('2026-01-31', 'ArrowDown', 'week'), null)
  assert.equal(move('2026-01-31', 'ArrowRight', 'day'), null)
  assert.equal(move('2026-01-31', 'Enter'), null)
})

test('keyboard selection moves the visible range and stops at the last loaded day', () => {
  const state = calendar()
  try {
    state.setCalView('month')
    state.goToday()
    const today = state.selectedDayKey.value
    const next = state.moveCalDay(today, 'PageDown')
    assert.equal(state.selectedDayKey.value, next)
    assert.equal(
      state.calendarDays.value.some((day) => day.key === next && day.inMonth),
      true,
    )
    state.setCalView('week')
    let key = state.selectedDayKey.value
    for (let i = 0; i < 40; i += 1) key = state.moveCalDay(key, 'PageDown') || key
    assert.equal(state.moveCalDay(key, 'PageDown'), null)
    assert.equal(state.selectedDayKey.value, key)
    assert.equal(
      state.calendarDays.value.some((day) => day.key === key),
      true,
    )
  } finally {
    state.dispose()
  }
})
