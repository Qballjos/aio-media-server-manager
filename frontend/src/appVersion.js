import { startGuardedInterval } from './pageVisible.js'

// An open tab keeps running the code it loaded with, even after the appliance updates.
// Compare /health against the build seen first and tell the page when it changes.

export function versionKey(health) {
  if (!health?.version) return ''
  return `${health.version}@${health.git_sha || ''}`
}

/** Returns a function that takes a /health payload and answers "is this a newer build?". */
export function createVersionTracker() {
  let baseline = ''
  return (health) => {
    const key = versionKey(health)
    if (!key) return false // the manager is restarting or the response is unusable
    if (!baseline) {
      baseline = key
      return false
    }
    return key !== baseline
  }
}

async function fetchHealth() {
  const res = await fetch('/health', { cache: 'no-store', credentials: 'same-origin' })
  return res.ok ? res.json() : null
}

/** Polls while the page is visible and calls onNewVersion once; returns a stop function. */
export function watchForNewVersion(onNewVersion, { intervalMs = 60000, load = fetchHealth } = {}) {
  const isNewer = createVersionTracker()
  let stop = () => {}
  let done = false
  const check = async () => {
    if (done) return
    try {
      if (isNewer(await load())) {
        done = true
        stop()
        onNewVersion()
      }
    } catch {
      // Offline or restarting: try again on the next tick.
    }
  }
  stop = startGuardedInterval(check, intervalMs, { immediate: true })
  return () => stop()
}
