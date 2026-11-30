import { computed, onBeforeUnmount, ref } from 'vue'
import { apiError, apiRequest as defaultApiRequest, readJson as defaultReadJson } from '../api.js'
import { t } from '../i18n/index.js'
import { formatUptime } from '../format.js'

/** Settings → Updates: check now, and update one or all catalog apps while showing the running step. */
export function useSettingsUpdates({ snapshot, saving, error, notice, loadAll, emit, preflightReview, apiRequest = defaultApiRequest, readJson = defaultReadJson }) {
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
  let updateTimer = null
  const catalogUpdates = computed(() => (snapshot.value.updates?.available || []).filter((item) => item.kind !== 'appliance'))

  function updateLabel(item) {
    return item.display_name || item.name
  }

  async function watchUpdate(name) {
    const started = Date.now()
    const tick = async () => {
      updateElapsed.value = formatUptime((Date.now() - started) / 1000)
      try {
        const res = await apiRequest('/api/catalog/install-jobs')
        const job = res.ok ? ((await readJson(res)).jobs || []).find((row) => row.name === name) : null
        if (job?.status === 'updating' && updatingApp.value === name) updateStep.value = job.message
      } catch (_) {
        /* the next tick tries again */
      }
    }
    updateStep.value = t('Starting the update…')
    updateElapsed.value = ''
    updateTimer = setInterval(tick, 2000)
  }

  async function applyAppUpdate(item) {
    if (preflightReview.value && !(await preflightReview.value.review(item.name, 'update'))) return { ok: false, reason: t('Cancelled') }
    updatingApp.value = item.name
    watchUpdate(item.name)
    try {
      const res = await apiRequest(`/api/applications/${item.name}/update`, { method: 'POST' })
      const data = await readJson(res)
      // Updated but not running again (the VPN it needs is down, say): the new version is in, the app is not.
      if (res.ok && data.status === 'updated') return { ok: true, version: data.version || item.latest_version, stopped: data.start_error || '' }
      return { ok: false, reason: apiError(data, t('update failed')) }
    } catch (err) {
      return { ok: false, reason: err.message || t('update failed') }
    } finally {
      clearInterval(updateTimer)
      updatingApp.value = ''
      updateStep.value = ''
    }
  }

  async function updateOneApp(item) {
    error.value = ''
    notice.value = ''
    const result = await applyAppUpdate(item)
    // Reload first: loadAll clears the error line.
    await loadAll()
    emit('updates')
    if (result.ok && result.stopped) error.value = t('{app} updated to {version}, but it is stopped: {reason}', { app: updateLabel(item), version: result.version, reason: result.stopped })
    else if (result.ok) notice.value = t('{app} updated to {version}.', { app: updateLabel(item), version: result.version })
    else error.value = t('{app} was not updated: {reason}', { app: updateLabel(item), reason: result.reason })
  }

  async function updateAllApps() {
    error.value = ''
    notice.value = ''
    const items = [...catalogUpdates.value]
    const failed = []
    const stopped = []
    for (const [index, item] of items.entries()) {
      updateAllProgress.value = t('Updating {index} of {total}: {app}…', { index: index + 1, total: items.length, app: updateLabel(item) })
      const result = await applyAppUpdate(item)
      if (!result.ok) failed.push(`${updateLabel(item)} (${result.reason})`)
      else if (result.stopped) stopped.push(`${updateLabel(item)} (${result.stopped})`)
    }
    updateAllProgress.value = ''
    await loadAll()
    emit('updates')
    const problems = [failed.length ? t('Not updated: {apps}.', { apps: failed.join(', ') }) : '', stopped.length ? t('Updated but stopped: {apps}.', { apps: stopped.join(', ') }) : ''].filter(Boolean)
    if (problems.length) error.value = t('Updated {count} of {total}. {problems}', { count: items.length - failed.length, total: items.length, problems: problems.join(' ') })
    else notice.value = t('Updated all {count} apps.', { count: items.length })
  }

  onBeforeUnmount(() => clearInterval(updateTimer))

  return { updatingApp, updateAllProgress, updateStep, updateElapsed, catalogUpdates, runUpdateCheck, updateOneApp, updateAllApps }
}
