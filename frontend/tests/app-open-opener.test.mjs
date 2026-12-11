import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

const source = readFileSync(new URL('../src/appOpen.js', import.meta.url), 'utf8')
  .replace(/^import\s[^']*'[^']*'\n/gm, '')
  .replace('export async function', 'async function')

function open(name, data) {
  const dashboard = {}
  const tab = { opener: dashboard, location: { href: '' }, postMessage() {} }
  const window = {
    location: { origin: 'http://localhost:8080' },
    open: () => tab,
    addEventListener() {},
    removeEventListener() {},
  }
  const env = {
    window,
    URL,
    setTimeout: () => 1,
    clearTimeout() {},
    useToasts: () => ({ showToast() {} }),
    apiJson: async () => ({ res: { ok: true }, data }),
  }
  const { openApp } = runInNewContext(`${source}\n;({openApp})`, env)
  return { tab, dashboard, run: () => openApp({ preventDefault() {} }, name, 'http://fallback:8989') }
}

test('apps without a sign-in helper open with no opener', async () => {
  const { tab, run } = open('sonarr', { url: 'http://localhost:8989' })
  await run()
  assert.equal(tab.opener, null)
  assert.equal(tab.location.href, 'http://localhost:8989')
})

test('the fallback link also opens with no opener', async () => {
  const { tab, run } = open('sonarr', {})
  await run()
  assert.equal(tab.opener, null)
  assert.equal(tab.location.href, 'http://fallback:8989')
})

test('sign-in helpers keep the opener for their handshake', async () => {
  const { tab, dashboard, run } = open('cleanuparr', {
    url: 'http://localhost:11011/aio-login.html',
    handoff: 'cleanuparr-session',
    tokens: { accessToken: 'a', refreshToken: 'r' },
  })
  await run()
  assert.equal(tab.opener, dashboard)
})
