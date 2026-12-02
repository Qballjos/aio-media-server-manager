import assert from 'node:assert/strict'
import test from 'node:test'

function memoryStorage(initial = {}) {
  const items = new Map(Object.entries(initial))
  return {
    getItem: (key) => (items.has(key) ? items.get(key) : null),
    setItem: (key, value) => items.set(key, String(value)),
    removeItem: (key) => items.delete(key),
    has: (key) => items.has(key),
  }
}

test('the session is cookie-only: legacy bearer tokens are dropped and never sent', async () => {
  globalThis.localStorage = memoryStorage({ amm_token: 'old-jwt' })
  globalThis.sessionStorage = memoryStorage()
  globalThis.document = { cookie: 'amm_csrf=cookie-csrf' }
  const sent = []
  globalThis.fetch = async (url, options) => {
    sent.push(options)
    return { status: 200 }
  }

  const api = await import('../src/api.js')
  assert.equal(localStorage.has('amm_token'), false)
  assert.equal(api.getAuthToken, undefined)

  api.applySession({ access_token: 'ignored', csrf_token: 'login-csrf' })
  assert.equal(localStorage.has('amm_token'), false)
  await api.apiRequest('/api/settings', { method: 'PATCH', body: '{}' })
  const headers = sent[0].headers
  assert.equal(headers.Authorization, undefined)
  // The cookie rotates with each session, so it wins over the tab's stored copy.
  assert.equal(headers['X-CSRF-Token'], 'cookie-csrf')
  assert.equal(sent[0].credentials, 'include')
})
