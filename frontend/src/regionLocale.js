/**
 * Locale for dates and times: the viewer's region, independent of the dashboard language.
 *
 * Browsers report their region through Intl. Many people outside the US run an
 * "English (United States)" browser, which would give them a 12-hour clock and
 * month-first dates; when that browser sits in a non-American time zone we use
 * British English conventions (24-hour clock, day first) instead.
 */
const US_TIME_ZONES = /^(America|US|Pacific)\//

export function resolveRegionLocale({ locale = 'en-US', timeZone = '' } = {}) {
  const tag = String(locale || 'en-US')
  if (/^en-US\b/i.test(tag) && timeZone && !US_TIME_ZONES.test(timeZone)) return 'en-GB'
  return tag
}

let cached = ''

export function regionLocale() {
  if (!cached) {
    try {
      cached = resolveRegionLocale(Intl.DateTimeFormat().resolvedOptions())
    } catch (_) {
      cached = 'en-GB'
    }
  }
  return cached
}
