import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const read = (name) => readFileSync(new URL(`../src/${name}`, import.meta.url), 'utf8')
const card = read('MemberTitleCard.vue')
const discovery = read('MediaDiscovery.vue')

test('the card offers no request when the title has nothing left to request', () => {
  assert.match(card, /!item\.value\.available && !item\.value\.requestUnavailable/)
  assert.match(card, /<div v-if="wanted" class="tc-actions">/)
  assert.match(card, /\$t\('Nothing left to request\.'\)/)
})

test('send() refuses a title that is unavailable to request', () => {
  assert.match(card, /if \(submitting\.value \|\| !wanted\.value\) return/)
})

test('member Top 10 and posters open the card with the whole row', () => {
  assert.match(discovery, /function openMemberTitle\(item\) \{\s*const raw = item\.raw \|\| \{\}/)
  assert.match(discovery, /titleCard\.value\?\.open\(raw\)/)
})
