import { fileURLToPath, pathToFileURL } from 'node:url'

/**
 * Serves `virtual:amm-locale/<code>` as the messages for one language, generated
 * from `src/i18n/locales/table.js` (the file translators edit). Each language
 * becomes its own lazy chunk, so visitors only download the one they use.
 */
const TABLE_PATH = fileURLToPath(new URL('./src/i18n/locales/table.js', import.meta.url))
const PREFIX = 'virtual:amm-locale/'
const RESOLVED = '\0amm-locale:'
export const TRANSLATED = ['nl', 'de', 'fr']

export function localeMessages(table, code) {
  const index = TRANSLATED.indexOf(code)
  if (index < 0) throw new Error(`Unknown translated locale: ${code}`)
  const messages = {}
  for (const [key, values] of Object.entries(table)) {
    if (values[index]) messages[key] = values[index]
  }
  return messages
}

export default function localesPlugin() {
  return {
    name: 'amm-locales',
    resolveId(id) {
      if (!id.startsWith(PREFIX)) return null
      const code = id.slice(PREFIX.length)
      if (!TRANSLATED.includes(code)) this.error(`Unknown locale module: ${id}`)
      return RESOLVED + code
    },
    async load(id) {
      if (!id.startsWith(RESOLVED)) return null
      this.addWatchFile?.(TABLE_PATH)
      // Cache-bust so a dev server picks up edits to the table.
      const { TABLE } = await import(`${pathToFileURL(TABLE_PATH).href}?t=${Date.now()}`)
      return `export default ${JSON.stringify(localeMessages(TABLE, id.slice(RESOLVED.length)))}`
    },
  }
}
