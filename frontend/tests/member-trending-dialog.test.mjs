import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const src = readFileSync(new URL('../src/MemberTrendingDialog.vue', import.meta.url), 'utf8')
const discovery = readFileSync(new URL('../src/MediaDiscovery.vue', import.meta.url), 'utf8')

test('the dialog offers no Request when the title has nothing left to request', () => {
  assert.match(src, /v-if="!item\.available && !item\.requestUnavailable"/)
  assert.match(src, /v-if="item\.requestUnavailable"[^>]*>\s*\{\{ \$t\('Nothing left to request\.'\) \}\}/)
})

test('request() refuses a title that is unavailable to request', () => {
  assert.match(src, /if \(!item\.value \|\| item\.value\.available \|\| item\.value\.requestUnavailable\) return/)
})

test('member Top 10 and posters open the dialog with the whole row', () => {
  assert.match(discovery, /function openMemberTitle\(item\) \{\s*const raw = item\.raw \|\| \{\}/)
  assert.match(discovery, /trendingDialog\.value\?\.open\(raw\)/)
})
