import { test } from 'node:test'
import assert from 'node:assert/strict'
import { WIDGETS, normalizeLayout } from '../src/homeGrid.js'
import {
  CATEGORIES,
  calendarItems,
  categoryOf,
  downloadItems,
  hiddenRetiredIds,
  liveEl,
  lookHasContent,
  memberTopItems,
  topItems,
  memberCalendarItems,
  memberNewItems,
  memberPickerCategories,
  memberRequestItems,
  memberTrendingItems,
  newItems,
  playingItems,
  pickerCategories,
  requestItems,
  trendingItems,
  unavailableLooks,
} from '../src/homeLooks.js'
import { MEMBER_DEFAULT_IDS, MEMBER_WIDGETS, defaultMemberLayout } from '../src/memberHomeLayout.js'

const entries = CATEGORIES.flatMap((category) => category.entries)
const allEntryIds = entries.flatMap((entry) => entry.ids)
const FULL_CTX = { apps: ['sonarr', 'radarr', 'seerr', 'holyarrs'], seerr: true, hasMediaServer: true, holyOnly: false }
const ids = (items) => items.map((item) => item.key)
const ALL_ITEM_KEYS = ['key', 'title', 'line', 'poster', 'backdrop', 'hero', 'banner', 'logo', 'date', 'url', 'app', 'state', 'progress', 'askedBy']

test('every WIDGETS id is in exactly one entry', () => {
  for (const id of Object.keys(WIDGETS)) {
    const count = allEntryIds.filter((entryId) => entryId === id).length
    assert.equal(count, 1, `${id} appears in ${count} entries`)
  }
  assert.equal(allEntryIds.length, Object.keys(WIDGETS).length)
})

test('every entry id is a real widget id', () => {
  for (const id of allEntryIds) assert.ok(Object.hasOwn(WIDGETS, id), `${id} is not a widget`)
})

test('entry labels are unique and every entry has a hint', () => {
  const labels = entries.map((entry) => entry.label)
  assert.equal(new Set(labels).size, labels.length)
  for (const entry of entries) assert.ok(entry.hint.length > 0, `${entry.label} has a hint`)
})

test('categoryOf finds the category of an id', () => {
  assert.equal(categoryOf('newBillboard'), 'new')
  assert.equal(categoryOf('holysoon'), 'calendar')
  assert.equal(categoryOf('sysStrip'), 'system')
  assert.equal(categoryOf('nope'), null)
})

test('pickerCategories drops HolyArrs looks when HolyArrs is not installed', () => {
  const ctx = { apps: ['sonarr', 'radarr'], seerr: false, hasMediaServer: false, holyOnly: false }
  const offered = pickerCategories(unavailableLooks(ctx)).flatMap((c) => c.entries.map((e) => e.id))
  for (const id of ['holynew', 'holysoon', 'holyasks', 'holyarrs']) assert.ok(!offered.includes(id), `${id} dropped`)
  assert.ok(offered.includes('newBillboard'), 'a new look still offered')
})

test('pickerCategories keeps the available source of an alternative entry', () => {
  // With no new calendar look available, the older Coming up entry is still offered, from its available source.
  const offered = pickerCategories(['calWeek', 'calNext']).flatMap((c) => c.entries)
  const coming = offered.find((e) => e.label === 'Coming up')
  assert.equal(coming.id, 'arrsoon')
})

test('pickerCategories hides retired looks where a new look of the category is offered', () => {
  const RETIRED = ['arrnew', 'holynew', 'recent', 'trending', 'arrtrending', 'arrasks', 'holyasks', 'requests', 'arrsoon', 'holysoon', 'arrbrief', 'arrbusy', 'playing']
  const offered = pickerCategories([]).flatMap((c) => c.entries.map((e) => e.id))
  for (const id of RETIRED) assert.ok(!offered.includes(id), `${id} is still offered`)
  for (const id of ['approvals', 'downloads', 'other', 'calendar', 'arragenda', 'greeting', 'searchbar', 'holyarrs', 'storage', 'server', 'attention']) {
    assert.ok(offered.includes(id), `${id} is offered`)
  }
  for (const id of RETIRED) assert.ok(Object.hasOwn(WIDGETS, id), `${id} stays in WIDGETS`)
})

test('retired looks stay offered in a category with no new look available', () => {
  const unavailable = ['calWeek', 'calNext']
  assert.ok(!hiddenRetiredIds(unavailable).includes('arrsoon'))
  const offered = pickerCategories(unavailable).flatMap((c) => c.entries.map((e) => e.id))
  assert.ok(offered.includes('arrsoon'))
  assert.ok(offered.includes('arrbrief'))
})

test('hiddenRetiredIds lists only the retired ids of categories with a new look', () => {
  const hidden = hiddenRetiredIds([])
  assert.ok(hidden.includes('playing'))
  assert.ok(hidden.includes('sysStrip') === false)
  assert.ok(!hidden.includes('storage'), 'storage is offered again')
  assert.ok(!hidden.includes('attention'), 'attention is offered again')
})

test('pickerCategories drops empty categories and keeps the shape', () => {
  const categories = pickerCategories(unavailableLooks({ apps: [], seerr: false, hasMediaServer: false }))
  for (const category of categories) {
    assert.ok(category.entries.length > 0)
    for (const entry of category.entries) assert.deepEqual(Object.keys(entry).sort(), ['hint', 'id', 'label'])
  }
  assert.ok(!categories.some((c) => c.id === 'playing'))
})

test('unavailableLooks follows the sources', () => {
  const none = unavailableLooks({ apps: [] })
  assert.ok(none.includes('newBillboard'))
  assert.ok(!unavailableLooks(FULL_CTX).includes('newBillboard'))
  assert.ok(!unavailableLooks({ apps: [], hasMediaServer: true }).includes('newBillboard'))
  assert.ok(unavailableLooks({ apps: ['sonarr'], holyOnly: true }).includes('trendTop'))
  assert.ok(unavailableLooks({ apps: ['sonarr'], holyOnly: true }).includes('trendTopTv'))
  assert.ok(!unavailableLooks({ apps: [] }).includes('dlPosters'))
  assert.ok(!unavailableLooks({ apps: [] }).includes('sysStrip'))
})

const arrFeed = {
  new: [
    { name: 'Dune', line: 'Movie', poster: 'p1', backdrop: 'b1', logo: 'l1', date: '2026-06-01', open_url: 'http://sonarr/x', open_app: 'radarr', hero: 'h1', banner: 'bn1' },
  ],
  soon: [
    { name: 'Show', kind: 'episode', season: 2, episode: 4, episode_name: 'Pilot', network: 'HBO', date: '2099-01-02T00:00:00Z', poster: 'sp', image: 'sb', state: '', open_url: 'u2', open_app: 'sonarr' },
    { name: 'Old', kind: 'episode', season: 1, episode: 1, date: '2000-01-01T00:00:00Z', poster: 'op' },
    { name: 'Movie', kind: 'digital', date: '2099-01-01', poster: 'mp' },
  ],
  asks: [{ id: 7, name: 'Film', state: 'asked', state_label: 'Asked', asked_by: 'Ann', poster: 'fp', progress: 40, open_url: 'ask-url', open_app: 'seerr' }],
}
const holyFeed = { new: [{ name: 'Holy one', line: 'x', href: 'holy-href', poster: 'hp', backdrop: 'hb' }], soon: [], asks: [] }
const snapshot = {
  recent: [{ source: 'jellyfin', title: 'Recent', detail: '2024', when: '2026-06-02', poster: 'rp', url: 'ru' }],
  trending: [{ source: 'seerr', title: 'Trend', detail: '2025', poster: 'tp', backdrop: 'tb', url: 'tu' }],
  downloads: [{ download_id: 'd1', title: 'Grab', status: 'Downloading', progress: 50, eta: '1:00' }],
}

test('newItems reads the arr rows and keeps the raw row', () => {
  const [item] = newItems({ holyOnly: false, arrFeed, holyFeed, snapshot })
  assert.equal(item.title, 'Dune')
  assert.equal(item.url, 'http://sonarr/x')
  assert.equal(item.app, 'radarr')
  assert.equal(item.hero, 'h1')
  assert.equal(item.banner, 'bn1')
  assert.equal(item.raw, arrFeed.new[0])
  for (const key of ALL_ITEM_KEYS) assert.ok(key in item, `has ${key}`)
})

test('newItems uses HolyArrs rows when holyOnly and falls back to recent titles', () => {
  const [holy] = newItems({ holyOnly: true, arrFeed, holyFeed, snapshot })
  assert.equal(holy.title, 'Holy one')
  assert.equal(holy.url, 'holy-href')
  assert.equal(holy.banner, '')
  const [recent] = newItems({ holyOnly: false, arrFeed: { new: [] }, recent: snapshot.recent })
  assert.equal(recent.title, 'Recent')
  assert.equal(recent.app, 'jellyfin')
  assert.deepEqual(newItems({}), [])
})

test('trendingItems maps the seerr trending list', () => {
  const [item] = trendingItems(snapshot.trending)
  assert.equal(item.title, 'Trend')
  assert.equal(item.backdrop, 'tb')
  assert.equal(item.app, 'seerr')
  assert.deepEqual(trendingItems(undefined), [])
})

test('requestItems maps asks with progress and who asked', () => {
  const [item] = requestItems({ arrFeed, holyOnly: false })
  assert.equal(item.title, 'Film')
  assert.equal(item.line, 'Asked')
  assert.equal(item.askedBy, 'Ann')
  assert.equal(item.progress, 40)
  assert.equal(item.url, 'ask-url')
})

test('calendarItems keeps upcoming rows only, soonest first', () => {
  const items = calendarItems({ arrFeed, now: Date.parse('2026-06-01T00:00:00Z') })
  assert.deepEqual(items.map((item) => item.title), ['Movie', 'Show'])
  assert.equal(items[1].line, 'S2E4 · Pilot · HBO')
  assert.equal(items[0].line, 'Digital release')
})

test('downloadItems reads progress and computes it from size when missing', () => {
  const [a, b] = downloadItems([
    ...snapshot.downloads,
    { id: 3, name: 'Arr', size: 200, left: 50, problem: '' },
  ])
  assert.equal(a.progress, 50)
  assert.equal(a.state, 'Downloading')
  assert.equal(b.progress, 75)
  assert.equal(b.title, 'Arr')
})

test('playingItems maps media sessions', () => {
  const [item] = playingItems([{ source: 'jellyfin', title: 'Film', detail: '2020', user: 'Ann', poster: 'pp', progress: 30, paused: true, url: 'pu' }])
  assert.equal(item.line, '2020 · Ann')
  assert.equal(item.state, 'paused')
  assert.equal(item.progress, 30)
})

test('lookHasContent is true only when the adapter has rows', () => {
  assert.equal(lookHasContent('newBillboard', { arrFeed, snapshot }), true)
  assert.equal(lookHasContent('trendTop', { snapshot: { trending: [] } }), false)
  assert.equal(lookHasContent('trendTop', { top: { movie: [], tv: [{ title: 'Show' }] } }), false)
  assert.equal(lookHasContent('trendTopTv', { top: { movie: [], tv: [{ title: 'Show' }] } }), true)
  assert.equal(lookHasContent('dlSpeed', { snapshot }), true)
  assert.equal(lookHasContent('playBackdrop', { playing: [] }), false)
  assert.equal(lookHasContent('sysStrip', {}), true)
  assert.equal(lookHasContent('greeting', {}), false)
})

// The saved layouts that were already in use, which must survive normalizeLayout unchanged.
const SAVED = {
  desktop: [
    ['greeting', 0, 0, 6, 1], ['searchbar', 6, 0, 6, 1], ['arrsoon', 0, 1, 5, 6], ['arrnew', 5, 1, 7, 6],
    ['arrtrending', 0, 7, 7, 6], ['arrasks', 7, 7, 5, 6], ['arragenda', 0, 13, 12, 8], ['arrbrief', 0, 21, 6, 5], ['arrbusy', 6, 21, 6, 5],
  ],
  tablet: [
    ['greeting', 0, 0, 8, 1], ['searchbar', 0, 1, 8, 1], ['arrnew', 0, 2, 8, 4], ['arrsoon', 0, 6, 4, 4], ['arrbusy', 4, 6, 4, 3],
    ['playing', 0, 12, 3, 3], ['attention', 3, 12, 3, 3], ['storage', 6, 12, 2, 3], ['downloads', 0, 15, 6, 3], ['server', 6, 15, 2, 3],
    ['other', 0, 18, 3, 4], ['arrbrief', 3, 18, 4, 4], ['arrasks', 0, 22, 8, 4], ['arragenda', 0, 26, 8, 6], ['arrtrending', 0, 32, 8, 4],
  ],
}

for (const [bp, rows] of Object.entries(SAVED)) {
  test(`the saved ${bp} layout survives normalizeLayout unchanged`, () => {
    const saved = rows.map(([id, x, y, w, h]) => ({ id, x, y, w, h }))
    const out = normalizeLayout(saved, bp)
    assert.equal(out.length, saved.length)
    for (const item of saved) {
      const kept = out.find((entry) => entry.id === item.id)
      assert.ok(kept, `${item.id} kept`)
      assert.deepEqual([kept.x, kept.y, kept.w, kept.h], [item.x, item.y, item.w, item.h], `${item.id} unchanged`)
    }
  })
}

const ADMIN_ONLY = [
  'downloads', 'other', 'arrbusy', 'playing', 'storage', 'server', 'attention', 'approvals',
  'holyarrs', 'holynew', 'holysoon', 'holyasks', 'arrnew', 'arrsoon', 'arrasks', 'arrbrief', 'arragenda', 'arrtrending',
  'playBackdrop', 'dlPosters', 'dlSpeed', 'sysStrip',
]

test('MEMBER_WIDGETS contains no admin-only id', () => {
  for (const id of ADMIN_ONLY) assert.ok(!Object.hasOwn(MEMBER_WIDGETS, id), `${id} is admin-only`)
})

test('the default member layout is unchanged', () => {
  assert.deepEqual(MEMBER_DEFAULT_IDS, ['greeting', 'searchbar', 'requests', 'recent', 'calendar', 'trending', 'limits', 'support'])
  for (const bp of ['phone', 'tablet', 'desktop']) {
    assert.deepEqual(defaultMemberLayout(bp).map((item) => item.id), MEMBER_DEFAULT_IDS)
  }
})

test('Top 10 films and series are two looks with their own lists', () => {
  assert.equal(WIDGETS.trendTop.label, 'Top 10 films')
  assert.equal(WIDGETS.trendTopTv.label, 'Top 10 series')
  const entries = CATEGORIES.find((c) => c.id === 'trending').entries.map((e) => e.ids[0])
  assert.ok(entries.includes('trendTop') && entries.includes('trendTopTv'))
  assert.equal(categoryOf('trendTopTv'), 'trending')
  const rows = [
    { title: 'A', mediaType: 'movie', mediaId: 1, status: 'available', play_url: 'http://jf/1', play_app: 'jellyfin' },
    { title: 'B', mediaType: 'movie', mediaId: 2, status: 'missing', can_request: true },
  ]
  const items = topItems(rows)
  assert.deepEqual(items.map((item) => item.title), ['A', 'B'])
  assert.equal(items[0].inLibrary, true)
  assert.equal(items[1].inLibrary, false)
  assert.equal(items[0].topList, true)
  assert.equal(items[1].raw.can_request, true)
  const member = memberTopItems([{ title: 'C', mediaType: 'tv', mediaId: 3, available: true }, { title: 'D', mediaType: 'tv', mediaId: 4 }])
  assert.deepEqual(member.map((item) => item.inLibrary), [true, false])
  assert.equal(member[0].raw.mediaType, 'tv')
})

test('member picker offers only member widgets', () => {
  const offered = memberPickerCategories().flatMap((c) => c.entries.map((e) => e.id))
  for (const id of offered) assert.ok(Object.hasOwn(MEMBER_WIDGETS, id), `${id} is a member widget`)
  for (const id of ['newBillboard', 'trendTop', 'trendTopTv', 'reqTiles', 'calNext', 'resume', 'limits']) assert.ok(offered.includes(id), `${id} offered`)
  assert.ok(!offered.some((id) => ADMIN_ONLY.includes(id)))
})

test('member adapters produce the shared item shape', () => {
  const [n] = memberNewItems([{ title: 'Yes', detail: '2024', poster: 'p', when: '2026-06-02' }])
  assert.equal(n.title, 'Yes')
  assert.equal(n.line, '2024')
  for (const key of ALL_ITEM_KEYS) assert.ok(key in n, `has ${key}`)
  assert.equal(memberTrendingItems([{ title: 'T', year: '2025' }])[0].line, '2025')
  const [r] = memberRequestItems([{ id: 9, title: 'R', status: 'pending', poster: 'rp', createdAt: '2026-01-01' }])
  assert.equal(r.key, '9')
  assert.equal(r.state, 'pending')
  const kept = memberRequestItems([
    { id: 1, title: 'A', status: 'approved' },
    { id: 2, title: 'B', status: 'declined' },
    { id: 3, title: 'C', status: 'asked' },
  ])
  assert.deepEqual(
    kept.map((item) => item.title),
    ['A', 'C'],
  )
})

test('declined member requests never reach the request looks', () => {
  assert.deepEqual(memberRequestItems([{ id: 4, title: 'D', status: 'declined' }]), [])
})

test('feed and recent looks use the rails rows, holy links go into HolyArrs', () => {
  const ctx = {
    recent: [{ title: 'R', detail: '2024', poster: 'rp', when: '2026-01-02', url: 'https://jf/r', source: 'jellyfin' }],
    holyOnly: true,
    holyUrl: 'https://holy.example/',
    holyFeed: { new: [{ name: 'H', href: '/title/9' }] },
  }
  const [h] = newItems(ctx)
  assert.equal(h.url, 'https://holy.example/title/9')
  assert.equal(h.app, 'holyarrs')
  const [fallback] = newItems({ ...ctx, holyFeed: { new: [] } })
  assert.equal(fallback.url, 'https://jf/r')
  assert.equal(fallback.app, 'jellyfin')
  const trend = trendingItems([{ title: 'T', url: 'https://seerr/t', mediaId: 5 }])
  assert.equal(trend[0].raw.mediaId, 5)
})

test('memberCalendarItems keeps upcoming rows, soonest first', () => {
  const rows = [
    { title: 'Late', when: '2099-05-01', kind: 'episode', detail: 'S1E2' },
    { title: 'Past', when: '2000-01-01', kind: 'episode' },
    { title: 'Early', when: '2099-04-01', kind: 'digital', available: true },
  ]
  const items = memberCalendarItems(rows, Date.parse('2026-06-01T00:00:00Z'))
  assert.deepEqual(items.map((item) => item.title), ['Early', 'Late'])
  assert.equal(items[0].state, 'available')
})

test('liveEl keeps the live widget ref: a picker preview copy never takes it', () => {
  const live = { isConnected: true, closest: () => null }
  const preview = { isConnected: true, closest: (sel) => (sel === '[data-home-preview]' ? {} : null) }
  assert.equal(liveEl(null, live), live)
  assert.equal(liveEl(live, preview), live)
  assert.equal(liveEl(live, null), live)
  assert.equal(liveEl({ isConnected: false }, null), null)
})
