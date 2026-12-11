import { computed, ref } from 'vue'
import { apiError, apiRequest as defaultApiRequest, readJson as defaultReadJson } from '../api.js'
import { t } from '../i18n/index.js'

/** Settings → Usenet: the provider server that is sent to SABnzbd and NZBGet. */
export function useSettingsUsenet({
  saving,
  error,
  notice,
  apiRequest = defaultApiRequest,
  readJson = defaultReadJson,
}) {
  const USENET_CLIENTS = { sabnzbd: 'SABnzbd', nzbget: 'NZBGet' }
  const usenet = ref({ server: null, clients: [] })
  const usenetForm = ref({ host: '', port: 563, ssl: true, username: '', password: '', connections: 8 })
  const usenetClientNames = computed(() =>
    (usenet.value.clients || []).map((name) => USENET_CLIENTS[name] || name),
  )

  async function loadUsenet() {
    try {
      const res = await apiRequest('/api/usenet')
      if (!res.ok) return
      const data = await readJson(res)
      usenet.value = data
      if (data.server) usenetForm.value = { ...usenetForm.value, ...data.server, password: '' }
      if (data.imported_from)
        notice.value = t('Usenet server taken over from {app}.', {
          app: USENET_CLIENTS[data.imported_from] || data.imported_from,
        })
    } catch (_) {
      /* the form still works without the saved values */
    }
  }

  function usenetSavedNotice(applied) {
    const names = Object.keys(applied || {})
    if (!names.length) return t('Usenet server saved. Install SABnzbd or NZBGet from Catalog to use it.')
    const sent = names.filter((name) => applied[name]).map((name) => USENET_CLIENTS[name] || name)
    const later = names.filter((name) => !applied[name]).map((name) => USENET_CLIENTS[name] || name)
    if (!later.length) return t('Usenet server saved and sent to {apps}.', { apps: sent.join(t(' and ')) })
    return t('Usenet server saved. {apps} could not be reached and gets it on its next start.', {
      apps: later.join(t(' and ')),
    })
  }

  async function saveUsenet() {
    saving.value = true
    error.value = ''
    notice.value = ''
    const body = {
      host: usenetForm.value.host,
      port: Number(usenetForm.value.port) || 563,
      ssl: !!usenetForm.value.ssl,
      username: usenetForm.value.username || '',
      connections: Number(usenetForm.value.connections) || 8,
    }
    if (usenetForm.value.password) body.password = usenetForm.value.password
    try {
      const res = await apiRequest('/api/usenet/server', { method: 'PUT', body: JSON.stringify(body) })
      const data = await readJson(res)
      if (!res.ok) {
        error.value = apiError(data, t('Could not save the Usenet server.'))
        return
      }
      usenet.value = { ...usenet.value, server: data.server }
      usenetForm.value.password = ''
      notice.value = usenetSavedNotice(data.applied)
    } catch (err) {
      error.value = err.message || t('Could not save the Usenet server.')
    } finally {
      saving.value = false
    }
  }

  return { usenet, usenetForm, usenetClientNames, loadUsenet, saveUsenet }
}
