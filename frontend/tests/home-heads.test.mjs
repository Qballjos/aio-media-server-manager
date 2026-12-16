import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'

const HEADS = /<(header|div)[^>]*class="[^"]*\b(?:home-rail-head|gh-head|home-widget-head|lk-head)\b[^"]*"[^>]*>([\s\S]*?)<\/\1>/g

test('widget headings carry no links; the items in a card already open the app', () => {
  const src = new URL('../src/', import.meta.url)
  const linked = readdirSync(src)
    .filter((name) => name.endsWith('.vue'))
    .flatMap((name) => [...readFileSync(new URL(name, src), 'utf8').matchAll(HEADS)]
      .filter((head) => /<a\s|href=/.test(head[2]))
      .map((head) => `${name}: ${head[2].match(/<h3[^>]*>(.*?)<\/h3>/)?.[1]}`))
  assert.deepEqual(linked, [])
})
