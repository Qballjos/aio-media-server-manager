import assert from 'node:assert/strict'
import test from 'node:test'

// Vue looks for a document when it loads, so it loads before the stub below.
await import('vue')

const attrs = new Map()
const cache = new Map()
globalThis.document = {
  documentElement: {
    style: { setProperty: () => {} },
    setAttribute: (name, value) => attrs.set(name, value),
    getAttribute: (name) => attrs.get(name) ?? null,
  },
  querySelector: () => null,
}
globalThis.localStorage = {
  getItem: (key) => cache.get(key) ?? null,
  setItem: (key, value) => cache.set(key, String(value)),
  removeItem: (key) => cache.delete(key),
}

const { getThemePreference, setThemePreference } = await import('../src/theme.js')
const { applyStyle, getStylePreference, uiStyle } = await import('../src/uiStyle.js')

test('cinema forces dark and leaving it restores the saved colour mode', () => {
  setThemePreference('light')
  applyStyle('cinema')
  assert.equal(attrs.get('data-style'), 'cinema')
  assert.equal(attrs.get('data-theme'), 'dark')
  assert.equal(uiStyle.value, 'cinema')
  assert.equal(getStylePreference(), 'cinema')
  // Choosing a colour mode while Cinema is on is remembered but not shown.
  setThemePreference('light')
  assert.equal(attrs.get('data-theme'), 'dark')
  applyStyle('glass')
  assert.equal(attrs.get('data-style'), 'glass')
  assert.equal(attrs.get('data-theme'), 'light')
  assert.equal(getThemePreference(), 'light')
})

test('an unknown style is glass', () => assert.equal(applyStyle('x'), 'glass'))

test('cinema styling only applies to cinema and leaves status colours and the accent alone', async () => {
  const { readFileSync } = await import('node:fs')
  const css = readFileSync(new URL('../src/cinema.css', import.meta.url), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '')
  const selectors = [...css.matchAll(/([^{};]+)\{/g)].map((match) => match[1].trim())
  assert.ok(selectors.length > 3)
  for (const selector of selectors) {
    if (selector.startsWith('@')) continue
    for (const part of selector.split(',\n'))
      assert.match(part.trim(), /^html\[data-style='cinema'\]/, part)
  }
  for (const name of ['--color-primary', '--color-danger', '--color-success', '--color-warning'])
    assert.ok(!css.includes(name), name)
})

const cinemaCss = async () =>
  (await import('node:fs'))
    .readFileSync(new URL('../src/cinema.css', import.meta.url), 'utf8')
    .replace(/\/\*[\s\S]*?\*\//g, '')

test('widget headings are compact in cinema', async () => {
  const rule = (await cinemaCss()).match(/\.home-card\b[^{}]*h3[^{}]*\{([^}]*)\}/)?.[1] || ''
  assert.match(rule, /font-size: 15px/)
  assert.match(rule, /font-weight: 700/)
})

test('the sideways upcoming row can be scrolled with a mouse', async () => {
  const css = await cinemaCss()
  const rule = css.match(/\.hf-soon \.hf-soon-body\s*\{([^}]*)\}/)?.[1] || ''
  assert.match(rule, /scrollbar-width: thin/)
  assert.match(css, /\.hf-soon-body::-webkit-scrollbar\s*\{[^}]*display: block/)
})
