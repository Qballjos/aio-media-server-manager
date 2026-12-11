import { reactive } from 'vue'
import { apiError, apiRequest as defaultApiRequest, readJson as defaultReadJson } from '../api.js'
import { t } from '../i18n/index.js'
import { formatUptime } from '../format.js'
import { updateProgressFor } from './useSettingsUpdates.js'

/** One update with live progress, for the Catalog dialog: start it, watch the app's job, keep the log after it ends. */
export function useUpdateRun({ apiRequest = defaultApiRequest, readJson = defaultReadJson } = {}) {
  const run = reactive({
    open: false,
    name: '',
    label: '',
    state: 'running',
    percent: 0,
    step: '',
    elapsed: '',
    detail: '',
    log: [],
    version: '',
  })
  let timer = null

  async function fetchJob(name) {
    const res = await apiRequest('/api/catalog/install-jobs')
    return res.ok ? ((await readJson(res)).jobs || []).find((row) => row.name === name) || null : null
  }

  async function start(name, label) {
    Object.assign(run, {
      open: true,
      name,
      label: label || name,
      state: 'running',
      percent: 3,
      step: t('Starting the update…'),
      elapsed: '',
      detail: '',
      log: [],
      version: '',
    })
    const started = Date.now()
    timer = setInterval(async () => {
      run.elapsed = formatUptime((Date.now() - started) / 1000)
      try {
        const job = await fetchJob(name)
        if (job && run.state === 'running') {
          run.log = job.history || []
          if (job.status === 'updating') {
            run.step = job.message
            run.percent = Math.max(run.percent, updateProgressFor(job.message))
          }
        }
      } catch (_) {
        /* the next tick tries again */
      }
    }, 1200)
    let result
    try {
      const res = await apiRequest(`/api/applications/${name}/update`, { method: 'POST' })
      const data = await readJson(res)
      if (res.ok && data.status === 'updated')
        result = { ok: true, version: data.version || '', stopped: data.start_error || '' }
      else result = { ok: false, reason: apiError(data, t('update failed')) }
    } catch (err) {
      result = { ok: false, reason: err.message || t('update failed') }
    } finally {
      clearInterval(timer)
    }
    try {
      run.log = (await fetchJob(name))?.history || run.log
    } catch (_) {
      /* keep the log we have */
    }
    run.version = result.version || ''
    if (result.ok && result.stopped) {
      run.state = 'stopped'
      run.percent = 100
      run.detail = t('Updated, but stopped: {reason}', { reason: result.stopped })
    } else if (result.ok) {
      run.state = 'done'
      run.percent = 100
      run.detail = t('Updated to {version}', { version: result.version || t('latest') })
    } else {
      run.state = 'failed'
      run.detail = t('Not updated: {reason}', { reason: result.reason })
    }
    return result
  }

  function close() {
    if (run.state === 'running') return
    run.open = false
  }

  return { run, start, close }
}
