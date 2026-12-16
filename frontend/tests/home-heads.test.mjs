import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'

const OPEN = /<(header|div)\b[^>]*class="[^"]*\b(?:home-rail-head|gh-head|home-widget-head|lk-head)\b[^"]*"[^>]*>/g

/** Each heading with everything inside it, nested blocks included. */
function heads(source) {
  return [...source.matchAll(OPEN)].map((open) => {
    const tags = new RegExp(`<(/?)${open[1]}\\b[^>]*?(/?)>`, 'g')
    tags.lastIndex = open.index
    let depth = 0
    for (let tag; (tag = tags.exec(source)); ) {
      if (!tag[2]) depth += tag[1] ? -1 : 1
      if (!depth) return source.slice(open.index, tags.lastIndex)
    }
    return source.slice(open.index)
  })
}

test('widget headings carry no links; the items in a card already open the app', () => {
  const src = new URL('../src/', import.meta.url)
  const linked = readdirSync(src)
    .filter((name) => name.endsWith('.vue'))
    .flatMap((name) => heads(readFileSync(new URL(name, src), 'utf8'))
      .filter((head) => /<a\s|href=/.test(head))
      .map((head) => `${name}: ${head.match(/<h3[^>]*>(.*?)<\/h3>/)?.[1]}`))
  assert.deepEqual(linked, [])
})
