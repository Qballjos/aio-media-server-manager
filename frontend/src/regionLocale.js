/**
 * Locale for dates and times: the viewer's region, with the dashboard language when it differs.
 *
 * Browsers report their region through Intl. Many people outside the US run an
 * "English (United States)" browser, which would give them a 12-hour clock and
 * month-first dates; when that browser sits in a non-American time zone we use
 * British English conventions (24-hour clock, day first) instead.
 *
 * When the dashboard is in Dutch, German or French and the browser speaks another
 * language, the browser's region is kept but the language follows the dashboard
 * (for example en-US in Amsterdam with a Dutch dashboard gives nl-NL). The region
 * falls back to the language's home country when the browser reports none.
 */
const US_TIME_ZONES = /^(America|US|Pacific)\//
const DASHBOARD_REGION = { nl: 'NL', de: 'DE', fr: 'FR' }

export function resolveRegionLocale({ locale = 'en-US', timeZone = '', language = '' } = {}) {
  const tag = String(locale || 'en-US')
  const dashboard = String(language || '').toLowerCase().split('-')[0]
  if (DASHBOARD_REGION[dashboard] && tag.split('-')[0].toLowerCase() !== dashboard) {
    // A US region on an English browser says little about the viewer's home country, so it falls back too.
    const own = /^[a-z]{2,3}-([A-Z]{2})\b/.exec(tag)?.[1]
    return `${dashboard}-${own && own !== 'US' ? own : DASHBOARD_REGION[dashboard]}`
  }
  if (/^en-US\b/i.test(tag) && timeZone && !US_TIME_ZONES.test(timeZone)) return 'en-GB'
  return tag
}

/** The dashboard language, as setLocale() records it on the document ('' outside the browser). */
export function dashboardLanguage() {
  try {
    return globalThis.document?.documentElement?.lang || ''
  } catch (_) {
    return ''
  }
}

// The browser part is fixed for the session; the dashboard language is read on every call, so a switch takes effect.
let cachedBrowser = null
let cached = { language: '', locale: '' }

export function regionLocale() {
  const language = dashboardLanguage()
  if (cached.locale && cached.language === language) return cached.locale
  if (cachedBrowser === null) {
    try {
      cachedBrowser = Intl.DateTimeFormat().resolvedOptions()
    } catch (_) {
      cachedBrowser = { locale: 'en-GB', timeZone: '' }
    }
  }
  cached = { language, locale: resolveRegionLocale({ ...cachedBrowser, language }) }
  return cached.locale
}
