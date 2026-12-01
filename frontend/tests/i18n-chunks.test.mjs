import test from 'node:test'
import assert from 'node:assert/strict'
import localesPlugin, { TRANSLATED } from '../vite-plugin-locales.js'
import { TABLE } from '../src/i18n/locales/table.js'

async function generated(code) {
  const plugin = localesPlugin()
  const id = plugin.resolveId(`virtual:amm-locale/${code}`)
  const source = await plugin.load.call({}, id)
  const module = await import(`data:text/javascript,${encodeURIComponent(source)}`)
  return module.default
}

test('each lazy locale chunk holds exactly its column of the translation table', async () => {
  assert.deepEqual(TRANSLATED, ['nl', 'de', 'fr'])
  for (const [index, code] of TRANSLATED.entries()) {
    const messages = await generated(code)
    assert.equal(Object.keys(messages).length, Object.keys(TABLE).length, code)
    for (const [key, values] of Object.entries(TABLE)) {
      assert.equal(messages[key], values[index], `${code}: ${key}`)
    }
  }
})
