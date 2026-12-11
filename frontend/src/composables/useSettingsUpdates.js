import { computed, onBeforeUnmount, ref } from 'vue'
import { apiError, apiRequest as defaultApiRequest, readJson as defaultReadJson } from '../api.js'
import { t } from '../i18n/index.js'
import { formatUptime } from '../format.js'

/**
 * How far along an update is, from the job message the backend reports. The backend reports steps, not bytes,
 * so this is a stage estimate: it only moves forward and reaches 100 when the job says it is done.
 */
const STAGES = [
  [/^Stopping/i, 10],
  [/^Backing up/i, 22],
  [/^Setting the current version aside/i, 32],
  [/^Installing the new version|^Finding release/i, 42],
  [/^Downloading/i, 55],
  [/^Extracting|^Installing binary/i, 72],
  [/^Setting file permissions/i, 80],
  [/^Starting/i, 88],
  [/^Waiting for/i, 94],
]

export function updateProgressFor(message, status = 'updating') {
  if (status === 'updated') return 100
  const hit = STAGES.find(([pattern]) => pattern.test(message || ''))
  return hit ? hit[1] : 5
}

/** Settings → Updates: check now, and update one or all catalog apps while showing the running step. */
export function useSettingsUpdates({
  snapshot,
  saving,
  error,
  notice,
  loadAll,
  emit,
  preflightReview,
  apiRequest = defaultApiRequest,
  readJson = defaultReadJson,
}) {
  async function runUpdateCheck() {
    saving.value = true
    error.value = ''
    notice.value = ''
    try {
      const res = await apiRequest('/api/updates/check', { method: 'POST' })
      const data = await readJson(res)
      if (!res.ok) {
        error.value = apiError(data, t('Update check failed.'))
        return
      }
      const count = (data.available || []).length
      notice.value = count ? t('{count} update(s) available.', { count }) : t('No updates found.')
      await loadAll()
      emit('updates')
    } catch (err) {
      error.value = err.message || t('Update check failed.')
    } finally {
      saving.value = false
    }
  }

  /** Settings → Updates: update one app, or all of them one after another (each update restarts its app). */
  const updatingApp = ref('')
  const updateAllProgress = ref('')
  /** Where the running update is (the app's job message) and how long it has taken. */
  const updateStep = ref('')
  const updateElapsed = ref('')
  /** 0-100 estimate for the running app, its step log, and a result row per app finished in this visit. */
  const updateProgress = ref(0)
  const updateLog = ref([])
  const updateResults = ref([])
  let updateTimer = null
  const catalogUpdates = computed(() =>
    (snapshot.value.updates?.available || []).filter((item) => item.kind !== 'appliance'),
  )

  function updateLabel(item) {
    return item.display_name || item.name
  }

  async function fetchJob(name) {
    const res = await apiRequest('/api/catalog/install-jobs')
    return res.ok ? ((await readJson(res)).jobs || []).find((row) => row.name === name) || null : null
  }

  async function watchUpdate(name) {
    const started = Date.now()
    updateProgress.value = 3
    updateLog.value = []
    const tick = async () => {
      updateElapsed.value = formatUptime((Date.now() - started) / 1000)
      try {
        const job = await fetchJob(name)
        if (job && updatingApp.value === name) {
          updateLog.value = job.history || []
          if (job.status === 'updating') {
            updateStep.value = job.message
            updateProgress.value = Math.max(updateProgress.value, updateProgressFor(job.message))
          }
        }
      } catch (_) {
        /* the next tick tries again */
      }
    }
    updateStep.value = t('Starting the update…')
    updateElapsed.value = ''
    updateTimer = setInterval(tick, 1200)
  }

  function recordResult(item, result) {
    updateResults.value = [
      ...updateResults.value.filter((row) => row.name !== item.name),
      {
        name: item.name,
        display_name: item.display_name,
        installed_version: item.installed_version,
        latest_version: result.version || item.latest_version,
        ok: result.ok,
        stopped: result.stopped || '',
        reason: result.reason || '',
        history: result.history || [],
      },
    ]
  }

  async function applyAppUpdate(item) {
    if (preflightReview.value && !(await preflightReview.value.review(item.name, 'update')))
      return { ok: false, reason: t('Cancelled') }
    updatingApp.value = item.name
    watchUpdate(item.name)
    let result
    try {
      const res = await apiRequest(`/api/applications/${item.name}/update`, { method: 'POST' })
      const data = await readJson(res)
      // Updated but not running again (the VPN it needs is down, say): the new version is in, the app is not.
      if (res.ok && data.status === 'updated')
        result = { ok: true, version: data.version || item.latest_version, stopped: data.start_error || '' }
      else result = { ok: false, reason: apiError(data, t('update failed')) }
    } catch (err) {
      result = { ok: false, reason: err.message || t('update failed') }
    } finally {
      clearInterval(updateTimer)
    }
    // One last read so the log shows the final step (updated, rolled back, failed).
    try {
      result.history = (await fetchJob(item.name))?.history || updateLog.value
    } catch (_) {
      result.history = updateLog.value
    }
    if (result.ok) updateProgress.value = 100
    recordResult(item, result)
    updatingApp.value = ''
    updateStep.value = ''
    updateLog.value = []
    return result
  }

  async function updateOneApp(item) {
    updateResults.value = []
    error.value = ''
    notice.value = ''
    const result = await applyAppUpdate(item)
    // Reload first: loadAll clears the error line.
    await loadAll()
    emit('updates')
    if (result.ok && result.stopped)
      error.value = t('{app} updated to {version}, but it is stopped: {reason}', {
        app: updateLabel(item),
        version: result.version,
        reason: result.stopped,
      })
    else if (result.ok)
      notice.value = t('{app} updated to {version}.', { app: updateLabel(item), version: result.version })
    else error.value = t('{app} was not updated: {reason}', { app: updateLabel(item), reason: result.reason })
  }

  async function updateAllApps() {
    updateResults.value = []
    error.value = ''
    notice.value = ''
    const items = [...catalogUpdates.value]
    const failed = []
    const stopped = []
    for (const [index, item] of items.entries()) {
      updateAllProgress.value = t('Updating {index} of {total}: {app}…', {
        index: index + 1,
        total: items.length,
        app: updateLabel(item),
      })
      const result = await applyAppUpdate(item)
      if (!result.ok) failed.push(`${updateLabel(item)} (${result.reason})`)
      else if (result.stopped) stopped.push(`${updateLabel(item)} (${result.stopped})`)
    }
    updateAllProgress.value = ''
    await loadAll()
    emit('updates')
    const problems = [
      failed.length ? t('Not updated: {apps}.', { apps: failed.join(', ') }) : '',
      stopped.length ? t('Updated but stopped: {apps}.', { apps: stopped.join(', ') }) : '',
    ].filter(Boolean)
    if (problems.length)
      error.value = t('Updated {count} of {total}. {problems}', {
        count: items.length - failed.length,
        total: items.length,
        problems: problems.join(' '),
      })
    else notice.value = t('Updated all {count} apps.', { count: items.length })
  }

  onBeforeUnmount(() => clearInterval(updateTimer))

  return {
    updatingApp,
    updateAllProgress,
    updateStep,
    updateElapsed,
    updateProgress,
    updateLog,
    updateResults,
    catalogUpdates,
    runUpdateCheck,
    updateOneApp,
    updateAllApps,
  }
}
