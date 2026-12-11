import { createI18n } from 'vue-i18n'

// English needs no catalog: the keys are English and `fallbackFormat` formats
// the key itself. Other languages are lazy chunks generated from
// locales/table.js by vite-plugin-locales.js, one per language.
const LOADERS = {
  nl: () => import('virtual:amm-locale/nl'),
  de: () => import('virtual:amm-locale/de'),
  fr: () => import('virtual:amm-locale/fr'),
}

export const LOCALES = [
  { code: 'en', label: 'English' },
  { code: 'nl', label: 'Nederlands' },
  { code: 'de', label: 'Deutsch' },
  { code: 'fr', label: 'Français' },
]

const STORAGE_KEY = 'amm-locale'
const KNOWN = new Set(LOCALES.map((item) => item.code))

export function isLocale(value) {
  return KNOWN.has(value)
}

/** Primary system language when it is one we ship; otherwise English. */
export function localeFromLanguage(language) {
  const code = String(language || '')
    .split(/[-_]/)[0]
    .toLowerCase()
  return isLocale(code) ? code : 'en'
}

export function browserLocale() {
  const language = typeof navigator === 'undefined' ? '' : navigator.language
  return localeFromLanguage(language)
}

export function readStoredLocale() {
  try {
    const stored = localStorage.getItem(STORAGE_KEY)
    return isLocale(stored) ? stored : ''
  } catch (_) {
    return ''
  }
}

function startingLocale() {
  return readStoredLocale() || browserLocale()
}

export const i18n = createI18n({
  legacy: false,
  globalInjection: true,
  locale: 'en',
  fallbackLocale: 'en',
  fallbackFormat: true,
  missingWarn: false,
  fallbackWarn: false,
  messages: { en: {} },
})

const loaded = new Map()

/** Fetch a language's messages once. Failures resolve, leaving English as the fallback. */
export function loadLocale(code) {
  if (!LOADERS[code]) return Promise.resolve()
  if (!loaded.has(code)) {
    const pending = LOADERS[code]()
      .then((module) => i18n.global.setLocaleMessage(code, module.default))
      .catch(() => loaded.delete(code))
    loaded.set(code, pending)
  }
  return loaded.get(code)
}

let latest = 0

/** Switch language once its messages are loaded; the last call wins. */
function switchTo(code) {
  const ticket = ++latest
  return loadLocale(code).then(() => {
    if (ticket !== latest) return
    i18n.global.locale.value = code
    if (typeof document !== 'undefined') document.documentElement.lang = code
  })
}

export function setLocale(code) {
  if (!isLocale(code)) return Promise.resolve()
  try {
    localStorage.setItem(STORAGE_KEY, code)
  } catch (_) {
    // Storage can be unavailable (private mode, quota); this cache is optional.
  }
  return switchTo(code)
}

export function applyLocaleFromProfile(code) {
  if (isLocale(code)) return setLocale(code)
  return Promise.resolve()
}

/** Apply the stored or system language; main.js awaits this before mounting. */
export function initLocale() {
  return switchTo(startingLocale())
}

export function t(key, params) {
  return i18n.global.t(key, params || {})
}
