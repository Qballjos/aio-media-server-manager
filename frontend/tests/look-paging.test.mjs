import { test } from 'node:test'
import assert from 'node:assert/strict'
import { ref } from 'vue'
import { pagedRows, lookRowKey } from '../src/composables/useLookFeeds.js'

const row = (name, extra = {}) => ({ name, date: '2026-01-01', ...extra })

test('later pages append after the seed and drop titles already shown', async () => {
  const seed = ref([row('A'), row('B')])
  const pages = { 2: { items: [row('B'), row('C')], done: false } }
  const pager = pagedRows({ seed, firstPage: 1, fetchPage: async (page) => pages[page] ?? null })

  assert.equal(await pager.more(), true)
  assert.deepEqual(pager.rows.value.map((r) => r.name), ['A', 'B', 'C'])
})

test('an empty or flagged-last page ends the feed', async () => {
  const seed = ref([row('A')])
  const calls = []
  const pager = pagedRows({
    seed,
    firstPage: 1,
    fetchPage: async (page) => {
      calls.push(page)
      return page === 2 ? { items: [row('B')], done: true } : { items: [row('Z')], done: false }
    },
  })

  await pager.more()
  assert.equal(await pager.more(), false)
  assert.deepEqual(calls, [2])
  assert.deepEqual(pager.rows.value.map((r) => r.name), ['A', 'B'])
})

test('an empty page ends the feed even when not flagged', async () => {
  const pager = pagedRows({ seed: ref([]), firstPage: 1, fetchPage: async () => ({ items: [], done: false }) })

  await pager.more()
  assert.equal(await pager.more(), false)
})

test('concurrent asks share one request', async () => {
  let requests = 0
  const pager = pagedRows({
    seed: ref([]),
    firstPage: 1,
    fetchPage: async () => {
      requests += 1
      await new Promise((resolve) => setTimeout(resolve, 5))
      return { items: [row('A')], done: false }
    },
  })

  await Promise.all([pager.more(), pager.more(), pager.more()])
  assert.equal(requests, 1)
})

test('a failed page is tried again on the next ask', async () => {
  let fail = true
  const pager = pagedRows({
    seed: ref([]),
    firstPage: 1,
    fetchPage: async () => {
      if (fail) throw new Error('down')
      return { items: [row('A')], done: false }
    },
  })

  assert.equal(await pager.more(), false)
  fail = false
  assert.equal(await pager.more(), true)
  assert.equal(pager.rows.value.length, 1)
})

test('the page cap ends the feed', async () => {
  const pager = pagedRows({
    seed: ref([]),
    firstPage: 1,
    maxPages: 2,
    fetchPage: async () => ({ items: [row('A')], done: false }),
  })

  await pager.more()
  await pager.more()
  assert.equal(await pager.more(), false)
})

test('rows with the same identity are one row', () => {
  assert.equal(lookRowKey(row('A', { id: 1 })), lookRowKey(row('A', { id: 1 })))
  assert.notEqual(lookRowKey(row('A', { id: 1 })), lookRowKey(row('A', { id: 2 })))
})
