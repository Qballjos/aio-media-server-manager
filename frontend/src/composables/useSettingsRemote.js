import { computed, ref } from 'vue'
import { apiError, apiRequest as defaultApiRequest, readJson as defaultReadJson } from '../api.js'
import { t } from '../i18n/index.js'

/** Settings → External access: Cloudflare tunnel status, public subdomains and Cloudflare Access. */
export function useSettingsRemote({
  form,
  error,
  notice,
  patchSettings,
  apiRequest = defaultApiRequest,
  readJson = defaultReadJson,
}) {
  const tunnelLive = ref({})
  const hostnameRoutes = ref([])
  const apiTokenConfigured = ref(false)
  const hostnameBusy = ref(false)
  const accessEmails = ref('')
  const accessIdps = ref([])
  const accessIdpError = ref('')
  const hostnameMeta = ref({
    tunnel_id: '',
    tunnel_account_id: '',
    tunnel_decode_error: '',
    tunnel_token_present: false,
    tunnel_connected: false,
    tunnel_enabled: false,
  })

  const publicTunnelChip = computed(() => {
    const tunnel = tunnelLive.value || {}
    const meta = hostnameMeta.value || {}
    const tokenOk = !!(tunnel.token_present || tunnel.token_saved || meta.tunnel_token_present)
    const connected = !!(tunnel.connected || meta.tunnel_connected)
    const enabled = !!(tunnel.enabled || meta.tunnel_enabled)

    if (connected) {
      return { cls: 'is-on', label: 'Cloudflare tunnel active' }
    }
    if (meta.tunnel_id) {
      return { cls: 'is-on', label: 'Cloudflare tunnel ready' }
    }
    if (tokenOk && enabled) {
      return {
        cls: meta.tunnel_decode_error ? 'is-warn' : 'is-on',
        label: meta.tunnel_decode_error
          ? 'Cloudflare tunnel — repaste token to publish'
          : 'Cloudflare tunnel ready',
      }
    }
    if (tokenOk) {
      return { cls: 'is-warn', label: 'Cloudflare tunnel configured' }
    }
    return { cls: 'is-warn', label: 'Cloudflare tunnel needed' }
  })

  async function refreshTunnelStatus() {
    try {
      const res = await apiRequest('/api/cloudflare/tunnel/status')
      if (res.ok) tunnelLive.value = await readJson(res)
    } catch (err) {
      console.error('Cloudflare tunnel status error:', err)
    }
  }

  async function pollTunnelUntilSettled(attempts = 8, delayMs = 1000) {
    for (let i = 0; i < attempts; i += 1) {
      await refreshTunnelStatus()
      const tunnel = tunnelLive.value || {}
      if (!tunnel.enabled) return
      if (tunnel.connected || (!tunnel.token_present && !tunnel.token_saved)) return
      if (tunnel.process && tunnel.process !== 'running' && tunnel.process !== 'starting' && i >= 2) return
      await new Promise((r) => setTimeout(r, delayMs))
    }
  }

  async function saveCloudflare() {
    const ok = await patchSettings({
      cloudflare_tunnel_enabled: form.value.cloudflare_tunnel_enabled,
      cloudflared_auto_update: form.value.cloudflared_auto_update,
      cloudflare_tunnel_token: form.value.cloudflare_tunnel_token || undefined,
      trusted_proxies: form.value.trusted_proxies,
      public_app_base_domain: form.value.public_app_base_domain,
    })
    if (!ok) return
    await pollTunnelUntilSettled()
    await refreshHostnames()
    const tunnel = tunnelLive.value || {}
    if (form.value.cloudflare_tunnel_enabled && !tunnel.connected) {
      error.value = tunnel.summary || t('Tunnel is enabled but not connected yet. Check cloudflared logs.')
    } else if (form.value.cloudflare_tunnel_enabled && tunnel.connected) {
      notice.value = t('Cloudflare Tunnel connected. Token saved on disk.')
    }
  }

  function hostnamePayload() {
    const hostnames = {}
    for (const row of hostnameRoutes.value || []) {
      hostnames[row.name] = {
        subdomain: String(row.subdomain || row.default_subdomain || row.name)
          .trim()
          .toLowerCase(),
        enabled: !!row.enabled && !!row.installed,
      }
    }
    return hostnames
  }

  async function refreshHostnames() {
    try {
      const res = await apiRequest('/api/cloudflare/hostnames')
      if (!res.ok) return
      const data = await readJson(res)
      hostnameRoutes.value = (data.routes || []).map((row) => ({ ...row }))
      apiTokenConfigured.value = !!data.api_token_configured
      hostnameMeta.value = {
        tunnel_id: data.tunnel_id || '',
        tunnel_account_id: data.tunnel_account_id || '',
        tunnel_decode_error: data.tunnel_decode_error || '',
        tunnel_token_present: !!data.tunnel_token_present,
        tunnel_connected: !!data.tunnel_connected,
        tunnel_enabled: !!data.tunnel_enabled,
      }
      if (data.public_app_base_domain != null) {
        form.value.public_app_base_domain = data.public_app_base_domain || ''
      }
      await refreshAccess()
    } catch (err) {
      console.error('Hostname list error:', err)
    }
  }

  async function refreshAccess() {
    try {
      const res = await apiRequest('/api/cloudflare/access')
      if (!res.ok) return
      const data = await readJson(res)
      const joined = (data.emails || []).join('\n')
      if (!accessEmails.value.trim()) accessEmails.value = joined
      accessIdps.value = data.identity_providers || []
      accessIdpError.value = data.idp_error || ''
    } catch (err) {
      console.error('Access status error:', err)
    }
  }

  async function saveHostnames() {
    hostnameBusy.value = true
    error.value = ''
    notice.value = ''
    try {
      const body = {
        hostnames: hostnamePayload(),
        public_app_base_domain: form.value.public_app_base_domain,
      }
      if (form.value.cloudflare_api_token) {
        body.cloudflare_api_token = form.value.cloudflare_api_token
      }
      const res = await apiRequest('/api/cloudflare/hostnames', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      })
      const data = await readJson(res)
      if (!res.ok) {
        error.value = apiError(data, t('Could not save subdomains.'))
        return
      }
      hostnameRoutes.value = (data.routes || []).map((row) => ({ ...row }))
      apiTokenConfigured.value = !!data.api_token_configured
      form.value.cloudflare_api_token = ''
      form.value.public_app_base_domain = data.public_app_base_domain || form.value.public_app_base_domain
      notice.value = t('Subdomains saved. Open UI will use them on HTTPS / public access.')
    } catch (err) {
      error.value = err?.message || t('Could not save subdomains.')
    } finally {
      hostnameBusy.value = false
    }
  }

  async function clearCloudflareApiToken() {
    hostnameBusy.value = true
    error.value = ''
    notice.value = ''
    try {
      const res = await apiRequest('/api/cloudflare/hostnames', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          hostnames: hostnamePayload(),
          cloudflare_api_token: '',
        }),
      })
      const data = await readJson(res)
      if (!res.ok) {
        error.value = apiError(data, t('Could not clear API token.'))
        return
      }
      apiTokenConfigured.value = !!data.api_token_configured
      form.value.cloudflare_api_token = ''
      notice.value = t('Cloudflare API token cleared.')
    } catch (err) {
      error.value = err?.message || t('Could not clear API token.')
    } finally {
      hostnameBusy.value = false
    }
  }

  async function publishHostnames() {
    const enabled = (hostnameRoutes.value || []).filter((row) => row.enabled)
    const count = enabled.length
    const preview = enabled
      .slice(0, 6)
      .map((row) => previewHostnameUrl(row))
      .filter((u) => u && u !== '—')
      .join('\n')
    const okConfirm = window.confirm(
      [
        count
          ? t('Publish {count} hostnames to Cloudflare?', { count })
          : t('Disable previously published hostnames in the tunnel?'),
        preview ? `\n${preview}${count > 6 ? '\n…' : ''}` : '',
        '\n' + t('These URLs are reachable from the internet unless you add Cloudflare Access.'),
        t('Hand-made Cloudflare dashboard hostnames you never published from AIO are left alone.'),
      ].join('\n'),
    )
    if (!okConfirm) return
    hostnameBusy.value = true
    error.value = ''
    notice.value = ''
    try {
      if (form.value.cloudflare_api_token) {
        const saveRes = await apiRequest('/api/cloudflare/hostnames', {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            hostnames: hostnamePayload(),
            public_app_base_domain: form.value.public_app_base_domain,
            cloudflare_api_token: form.value.cloudflare_api_token,
          }),
        })
        const saveData = await readJson(saveRes)
        if (!saveRes.ok) {
          error.value = apiError(saveData, t('Could not save API token before publish.'))
          return
        }
        form.value.cloudflare_api_token = ''
        apiTokenConfigured.value = !!saveData.api_token_configured
      }
      const res = await apiRequest('/api/cloudflare/hostnames/publish', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          hostnames: hostnamePayload(),
          public_app_base_domain: form.value.public_app_base_domain,
        }),
      })
      const data = await readJson(res)
      if (!res.ok) {
        error.value = apiError(data, t('Publish to Cloudflare failed.'))
        return
      }
      await refreshHostnames()
      const published = (data.published || []).length
      const removed = (data.removed || []).length
      const bits = [t('Published {count} hostnames to Cloudflare', { count: published })]
      if (removed) bits.push(t('removed {count} from the tunnel', { count: removed }))
      notice.value = `${bits.join('; ')}.${data.warning ? ` ${data.warning}` : ''}`
    } catch (err) {
      error.value = err?.message || t('Publish to Cloudflare failed.')
    } finally {
      hostnameBusy.value = false
    }
  }

  async function addCloudflareAccess() {
    const gated = (hostnameRoutes.value || []).filter((row) => row.enabled && row.access_gate)
    if (!gated.length) {
      error.value = t('Turn on Expose for at least one *Arr app, download client, Seerr, or NeutArr.')
      notice.value = ''
      return
    }
    const preview = gated
      .map((row) => previewHostnameUrl(row))
      .filter((url) => url && url !== '—')
      .join('\n')
    const okConfirm = window.confirm(
      [
        t('Add Cloudflare Access for {count} hostnames?', { count: gated.length }),
        preview ? `\n${preview}` : '',
        '\n' + t('Jellyfin, Plex, and this dashboard stay on their own login.'),
        t('Publish the tunnel first if these names are not public yet.'),
        t('Turning Expose off and running this again removes only the Access apps AIO created.'),
      ].join('\n'),
    )
    if (!okConfirm) return
    hostnameBusy.value = true
    error.value = ''
    notice.value = ''
    try {
      if (form.value.cloudflare_api_token) {
        const saveRes = await apiRequest('/api/cloudflare/hostnames', {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            hostnames: hostnamePayload(),
            public_app_base_domain: form.value.public_app_base_domain,
            cloudflare_api_token: form.value.cloudflare_api_token,
          }),
        })
        const saveData = await readJson(saveRes)
        if (!saveRes.ok) {
          error.value = apiError(saveData, t('Could not save API token before adding Access.'))
          return
        }
        form.value.cloudflare_api_token = ''
        apiTokenConfigured.value = !!saveData.api_token_configured
      }
      const res = await apiRequest('/api/cloudflare/hostnames/access', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          emails: accessEmails.value,
          hostnames: hostnamePayload(),
          public_app_base_domain: form.value.public_app_base_domain,
        }),
      })
      const data = await readJson(res)
      if (!res.ok) {
        error.value = apiError(data, t('Could not add Cloudflare Access.'))
        return
      }
      accessEmails.value = (data.emails || []).join('\n')
      accessIdps.value = data.identity_providers || accessIdps.value
      accessIdpError.value = ''
      await refreshHostnames()
      const applied = (data.applied || []).length
      const removed = (data.removed || []).length
      const bits = [t('Cloudflare Access is on {count} hostnames', { count: applied })]
      if (removed) bits.push(t('removed {count} Access apps AIO created', { count: removed }))
      notice.value = `${bits.join('; ')}.`
    } catch (err) {
      error.value = err?.message || t('Could not add Cloudflare Access.')
    } finally {
      hostnameBusy.value = false
    }
  }

  function previewHostnameUrl(row) {
    const base = String(form.value.public_app_base_domain || '')
      .trim()
      .replace(/^\.+|\.+$/g, '')
      .toLowerCase()
    const sub = String(row.subdomain || row.default_subdomain || row.name || '')
      .trim()
      .toLowerCase()
      .replace(/[^a-z0-9-]/g, '')
    if (!base || !sub) return '—'
    return `https://${sub}.${base}`
  }

  return {
    tunnelLive,
    hostnameRoutes,
    apiTokenConfigured,
    hostnameBusy,
    accessEmails,
    accessIdps,
    accessIdpError,
    hostnameMeta,
    publicTunnelChip,
    refreshTunnelStatus,
    refreshHostnames,
    saveCloudflare,
    saveHostnames,
    clearCloudflareApiToken,
    publishHostnames,
    addCloudflareAccess,
    previewHostnameUrl,
  }
}
