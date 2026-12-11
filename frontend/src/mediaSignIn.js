export const MEDIA_POLL_INTERVAL_MS = 2000

/**
 * Polls `check` until it returns a result, throws, the deadline passes or `stop()` is called.
 * `check` resolves to a truthy value when sign-in completed and to a falsy value while pending.
 * Only one request runs at a time: the next one is scheduled after the previous settles.
 */
export function pollMediaSignIn({
  check,
  expiresAt,
  onDone,
  onExpired,
  onError,
  interval = MEDIA_POLL_INTERVAL_MS,
  now = Date.now,
  timers = globalThis,
}) {
  let active = true
  let timer = null

  function stop() {
    active = false
    if (timer !== null) timers.clearTimeout(timer)
    timer = null
  }

  function schedule() {
    if (!active) return
    timer = timers.setTimeout(tick, Math.max(0, Math.min(interval, expiresAt - now())))
  }

  async function tick() {
    timer = null
    if (!active) return
    if (now() >= expiresAt) {
      stop()
      onExpired?.()
      return
    }
    let result
    try {
      result = await check()
    } catch (error) {
      if (!active) return
      stop()
      if (now() >= expiresAt) onExpired?.()
      else onError?.(error)
      return
    }
    if (!active) return
    if (result) {
      stop()
      onDone?.(result)
      return
    }
    schedule()
  }

  schedule()
  return {
    stop,
    get active() {
      return active
    },
  }
}

export function formatCountdown(seconds) {
  const total = Math.max(0, Math.ceil(seconds))
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, '0')}`
}
