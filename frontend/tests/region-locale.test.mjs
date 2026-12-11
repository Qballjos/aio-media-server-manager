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
