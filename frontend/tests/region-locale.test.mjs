import test from 'node:test'
import assert from 'node:assert/strict'
import { resolveRegionLocale } from '../src/regionLocale.js'

const time = (locale) =>
  new Date(2026, 11, 2, 17, 5).toLocaleTimeString(locale, { hour: '2-digit', minute: '2-digit' })

test('dates follow the browser region, not the dashboard language', () => {
  assert.equal(resolveRegionLocale({ locale: 'nl-NL', timeZone: 'Europe/Amsterdam' }), 'nl-NL')
  assert.equal(resolveRegionLocale({ locale: 'de-DE', timeZone: 'Europe/Berlin' }), 'de-DE')
  assert.equal(resolveRegionLocale({ locale: 'en-GB', timeZone: 'Europe/London' }), 'en-GB')
})

test('an English (US) browser outside the Americas uses a 24-hour clock', () => {
  const locale = resolveRegionLocale({ locale: 'en-US', timeZone: 'Europe/Amsterdam' })
  assert.equal(locale, 'en-GB')
  assert.equal(time(locale), '17:05')
})

test('US users keep their 12-hour clock', () => {
  assert.equal(resolveRegionLocale({ locale: 'en-US', timeZone: 'America/New_York' }), 'en-US')
  assert.equal(resolveRegionLocale({ locale: 'en-US', timeZone: 'Pacific/Honolulu' }), 'en-US')
})

test('a Dutch, German or French dashboard sets the language of dates, keeping the browser region', () => {
  assert.equal(resolveRegionLocale({ locale: 'en-US', timeZone: 'Europe/Amsterdam', language: 'nl' }), 'nl-NL')
  assert.equal(resolveRegionLocale({ locale: 'en-GB', timeZone: 'Europe/London', language: 'nl' }), 'nl-GB')
  assert.equal(resolveRegionLocale({ locale: 'en', timeZone: '', language: 'fr' }), 'fr-FR')
  assert.equal(resolveRegionLocale({ locale: 'de-DE', timeZone: 'Europe/Berlin', language: 'en' }), 'de-DE')
  assert.equal(resolveRegionLocale({ locale: 'nl-BE', timeZone: 'Europe/Brussels', language: 'nl' }), 'nl-BE')
  assert.equal(resolveRegionLocale({ locale: 'de-AT', timeZone: 'Europe/Vienna', language: 'de' }), 'de-AT')
})

test('the dashboard language is read from the document, and a switch takes effect', async () => {
  const hadDocument = 'document' in globalThis
  const previous = globalThis.document
  const root = { lang: 'en' }
  globalThis.document = { documentElement: root }
  try {
    const { regionLocale, dashboardLanguage } = await import('../src/regionLocale.js')
    assert.equal(dashboardLanguage(), 'en')
    const english = regionLocale()
    root.lang = 'nl'
    assert.equal(dashboardLanguage(), 'nl')
    const dutch = regionLocale()
    assert.ok(dutch.startsWith('nl'), `expected a Dutch locale, got ${dutch}`)
    root.lang = 'en'
    assert.equal(regionLocale(), english)
  } finally {
    if (hadDocument) globalThis.document = previous
    else delete globalThis.document
  }
})

test('a Dutch weekday is formatted with the Dutch names', () => {
  const monday = new Date(2026, 11, 7)
  assert.equal(monday.toLocaleDateString('nl-NL', { weekday: 'short' }).startsWith('ma'), true)
})
