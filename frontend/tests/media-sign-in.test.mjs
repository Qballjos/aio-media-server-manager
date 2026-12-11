import assert from 'node:assert/strict'
import test from 'node:test'
import { formatCountdown, pollMediaSignIn } from '../src/mediaSignIn.js'

const flush = () => new Promise((resolve) => setImmediate(resolve))

function setup(t, { expiresIn = 180_000, responses = [] } = {}) {
  t.mock.timers.enable({ apis: ['setTimeout', 'Date'], now: 0 })
  const calls = { check: 0, done: [], expired: 0, errors: [] }
  const queue = [...responses]
  const poll = pollMediaSignIn({
    check: async () => {
      calls.check += 1
      const next = queue.shift()
      if (next instanceof Error) throw next
      return next ?? null
    },
    expiresAt: Date.now() + expiresIn,
    onDone: (data) => calls.done.push(data),
    onExpired: () => {
      calls.expired += 1
    },
    onError: (error) => calls.errors.push(error.message),
  })
  const advance = async (ms) => {
    t.mock.timers.tick(ms)
    await flush()
  }
  return { poll, calls, advance }
}

test('polls every two seconds and stops once sign-in completes', async (t) => {
  const session = { account_id: 'a', csrf_token: 'c' }
  const { poll, calls, advance } = setup(t, { responses: [null, null, session] })
  await advance(1999)
  assert.equal(calls.check, 0)
  await advance(1)
  await advance(2000)
  await advance(2000)
  assert.equal(calls.check, 3)
  assert.deepEqual(calls.done, [session])
  assert.equal(poll.active, false)
  await advance(10_000)
  assert.equal(calls.check, 3, 'no requests after success')
})

test('stops at expiry and reports it instead of polling on', async (t) => {
  const { poll, calls, advance } = setup(t, { expiresIn: 5000 })
  for (let i = 0; i < 5; i += 1) await advance(1000)
  assert.equal(calls.check, 2)
  assert.equal(calls.expired, 1)
  assert.equal(poll.active, false)
  await advance(10_000)
  assert.equal(calls.check, 2, 'no requests after expiry')
  assert.equal(calls.expired, 1)
})

test('stops on an error', async (t) => {
  const failing = setup(t, { responses: [new Error('Nope')] })
  await failing.advance(2000)
  assert.deepEqual(failing.calls.errors, ['Nope'])
  assert.equal(failing.poll.active, false)
})

test('stops when cancelled', async (t) => {
  const cancelled = setup(t)
  cancelled.poll.stop()
  await cancelled.advance(10_000)
  assert.equal(cancelled.calls.check, 0)
})

test('never stacks requests while one is in flight', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout', 'Date'], now: 0 })
  let inFlight = 0,
    peak = 0,
    release
  const poll = pollMediaSignIn({
    check: () => {
      inFlight += 1
      peak = Math.max(peak, inFlight)
      return new Promise((resolve) => {
        release = () => {
          inFlight -= 1
          resolve(null)
        }
      })
    },
    expiresAt: 180_000,
  })
  t.mock.timers.tick(2000)
  t.mock.timers.tick(6000)
  await flush()
  assert.equal(peak, 1)
  release()
  await flush()
  poll.stop()
})

test('formats the countdown as minutes and seconds', () => {
  assert.equal(formatCountdown(180), '3:00')
  assert.equal(formatCountdown(61.2), '1:02')
  assert.equal(formatCountdown(-4), '0:00')
})
