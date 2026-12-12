import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

const source = readFileSync(fileURLToPath(new URL('../src/HomeWidgetPicker.vue', import.meta.url)), 'utf8')
const script = source.slice(source.indexOf('<script setup>'), source.indexOf('</script>'))
const template = source.slice(source.indexOf('<template>'), source.indexOf('</template>'))

test('picker previews sit in a data-home-preview stage, which liveEl and the looks check', () => {
  assert.match(template, /class="wp-prev-stage"[^>]*data-home-preview/)
})

test('the picker never fetches: no network calls or API helpers in its script', () => {
  assert.doesNotMatch(script, /\bfetch\(/)
  assert.doesNotMatch(script, /apiJson|from '\.\/api/)
  assert.doesNotMatch(script, /XMLHttpRequest|EventSource|WebSocket/)
})

test('the picker previews never emit more or load-on-scroll', () => {
  assert.doesNotMatch(template, /@more|@load-more|onMore|onLoadMore/)
  assert.doesNotMatch(script, /emit\(\s*['"](more|load-more)['"]/)
})

test('the sample rows are static: no text, no translations, no requests', () => {
  const start = script.indexOf('function sampleRows() {')
  assert.ok(start >= 0, 'sampleRows exists')
  const body = script.slice(start, script.indexOf('\n}\n', start))
  assert.doesNotMatch(body, /\bt\(|\$t|fetch|http|more/)
})

test('blank previews switch to sample rows, and the check runs after the previews draw', () => {
  assert.match(script, /function liveRender\(id\)/)
  assert.match(script, /nextTick\(checkBlank\)/)
  assert.match(template, /:render="liveRender\(entry\.id\)"/)
})

test('the This size and Every size toggle explains itself in a tooltip and a line of text', () => {
  assert.match(template, /:title="\$t\('This size adds a look only/)
  assert.match(template, /class="wp-seg-note"/)
})

test('mini-map names have a tooltip; the name stays ellipsised', () => {
  assert.match(template, /class="wp-tile-name" :title="\$t\(labelOf\(item\.id\)\)"/)
  assert.match(source, /\.wp-tile-name \{[^}]*text-overflow: ellipsis/)
})
