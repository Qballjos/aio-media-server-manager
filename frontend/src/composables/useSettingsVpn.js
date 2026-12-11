import { ref } from 'vue'
import { apiError, apiRequest as defaultApiRequest, readJson as defaultReadJson } from '../api.js'
import { t } from '../i18n/index.js'

/** Settings → VPN: the enable switch, saving the config and start/stop/restart of the tunnel. */
export function useSettingsVpn({
  form,
  vpnLive,
  saving,
  error,
  notice,
  patchSettings,
  emit,
  apiRequest = defaultApiRequest,
  readJson = defaultReadJson,
}) {
  const vpnBusy = ref(false)

  async function toggleVpn() {
    if (saving.value || vpnBusy.value) return
    saving.value = true
    const next = !form.value.vpn_enabled
    form.value.vpn_enabled = next
    const ok = await patchSettings({ vpn_enabled: next })
    if (!ok) form.value.vpn_enabled = !next
  }

  async function saveVpn() {
    // Do not resend vpn_enabled here — that would stop qBittorrent/Prowlarr and
    // bounce the tunnel. Enable/disable is only via the switch (toggleVpn).
    const payload = {
      vpn_provider: form.value.vpn_provider,
      vpn_protocol: form.value.vpn_protocol,
      vpn_config_path: form.value.vpn_config_path,
    }
    if (form.value.vpn_config_text) payload.vpn_config_text = form.value.vpn_config_text
    if (form.value.vpn_username) payload.vpn_username = form.value.vpn_username
    if (form.value.vpn_password) payload.vpn_password = form.value.vpn_password
    const ok = await patchSettings(payload)
    // The login lives only in the secret store; never keep it in the form after saving.
    if (ok) {
      form.value.vpn_username = ''
      form.value.vpn_password = ''
    }
  }

  async function controlVpn(action) {
    if (vpnBusy.value || saving.value) return
    if (!['start', 'stop', 'restart'].includes(action)) return
    vpnBusy.value = true
    error.value = ''
    notice.value = ''
    try {
      const res = await apiRequest(`/api/vpn/${action}`, { method: 'POST' })
      const data = await readJson(res)
      if (!res.ok) {
        error.value = apiError(
          data,
          t(
            action === 'start'
              ? 'Could not start VPN.'
              : action === 'restart'
                ? 'Could not restart VPN.'
                : 'Could not stop VPN.',
          ),
        )
        return
      }
      vpnLive.value = data
      form.value.vpn_enabled = !!data.enabled
      emit('vpn', data)
      const apps = (data.started_apps || []).join(', ')
      if (action === 'start' || action === 'restart') {
        if (data.tunnel_up) {
          notice.value = apps
            ? action === 'restart'
              ? t('VPN restarted. Started {apps} on the tunnel.', { apps })
              : t('VPN started. Started {apps} on the tunnel.', { apps })
            : t(action === 'restart' ? 'VPN restarted.' : 'VPN started.')
        } else {
          error.value = data.detail || data.last_error || t('VPN tunnel did not come up.')
        }
      } else if (data.enabled) {
        notice.value = t('VPN tunnel stopped. Kill switch stays on until you turn Enable VPN off.')
      } else {
        notice.value = apps
          ? t('VPN stopped. Started {apps} on the house network.', { apps })
          : t('VPN stopped.')
      }
    } catch (err) {
      error.value =
        err.message ||
        t(
          action === 'start'
            ? 'Could not start VPN.'
            : action === 'restart'
              ? 'Could not restart VPN.'
              : 'Could not stop VPN.',
        )
    } finally {
      vpnBusy.value = false
    }
  }

  return { vpnBusy, toggleVpn, saveVpn, controlVpn }
}
