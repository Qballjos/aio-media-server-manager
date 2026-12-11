import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'

function contrast(first, second) {
  const luminance = (hex) => {
    const [red, green, blue] = hex
      .slice(1)
      .match(/../g)
      .map((channel) => {
        const srgb = parseInt(channel, 16) / 255
        return srgb <= 0.04045 ? srgb / 12.92 : ((srgb + 0.055) / 1.055) ** 2.4
      })
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue
  }
  const a = luminance(first)
  const b = luminance(second)
  return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)
}

function tokens(css, selector) {
  const start = css.indexOf(`${selector} {`)
  assert.ok(start >= 0, `${selector} block exists`)
  const block = css.slice(start, css.indexOf('\n}', start))
  return Object.fromEntries(
    [...block.matchAll(/(--[\w-]+):\s*(#[0-9a-f]{6});/gi)].map(([, name, value]) => [
      name,
      value.toLowerCase(),
    ]),
  )
}

test('muted and dim text keep 4.5:1 contrast on the base colour and the glass tint of each theme', async () => {
  const css = await readFile(new URL('../src/style.css', import.meta.url), 'utf8')
  // The glass tint is an RGB triplet: dark 18 22 40, light white.
  for (const [selector, surfaces] of [
    ['[data-theme="dark"]', ['#121628']],
    ['[data-theme="light"]', ['#ffffff']],
  ]) {
    const theme = tokens(css, selector)
    for (const background of [theme['--bg-base'], ...surfaces]) {
      for (const role of ['--text-main', '--text-muted', '--text-dim']) {
        const ratio = contrast(theme[role], background)
        assert.ok(
          ratio >= 4.5,
          `${selector} ${role} (${theme[role]}) on ${background} is ${ratio.toFixed(2)}:1`,
        )
      }
    }
  }
})
