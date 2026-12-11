<script setup>
import { regionLocale } from './regionLocale.js'
import { useI18n } from 'vue-i18n'
import { computed, defineAsyncComponent, onBeforeUnmount, onMounted, provide, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { resolveSettingsSection, SETTINGS_GROUPS, SETTINGS_PAGES } from './settingsNavigation.js'
import SettingsSidebar from './SettingsSidebar.vue'
import IntegrationCheck from './IntegrationCheck.vue'
import RecommendedSettings from './settings/RecommendedSettings.vue'
import BackupSettings from './settings/BackupSettings.vue'
import { useBackups } from './composables/useBackups.js'
import { useInstalledApps } from './composables/useInstalledApps.js'
import { useSettingsAccount } from './composables/useSettingsAccount.js'
import { useSettingsRemote } from './composables/useSettingsRemote.js'
import { useSettingsUpdates } from './composables/useSettingsUpdates.js'
import { useSettingsUsenet } from './composables/useSettingsUsenet.js'
import { useSettingsVisuals } from './composables/useSettingsVisuals.js'
import { useSettingsVpn } from './composables/useSettingsVpn.js'
import SupportSettings from './settings/SupportSettings.vue'
import MediaUsersSettings from './settings/MediaUsersSettings.vue'
import NotificationSettings from './settings/NotificationSettings.vue'
import PreflightReview from './PreflightReview.vue'
const { t } = useI18n()
const preflightReview = ref(null)
import { apiError, apiRequest, readJson } from './api.js'
import { readHomepageWidgetDebug } from './homepageDebug.js'
import { versionLabel } from './statusChips.js'
import { dockHidden, setDockHidden } from './homeLayout.js'
import { timezoneChoices } from './timezones.js'
import TvConnections from './TvConnections.vue'
import HomeyConnections from './HomeyConnections.vue'
import {
  canPromptInstall,
  isIosDevice,
  isStandaloneDisplay,
  promptInstall,
  subscribePwaInstall,
} from './pwaInstall.js'
import { getThemePreference } from './theme.js'
import { getWallpaperPreference, getWallpaperImage } from './background.js'
import { saveHomepageWidgetDebugToProfile, applyVisualsFromProfile } from './visualsProfile.js'
import { DEFAULT_ACCENT } from './branding.js'
import { copyText } from './clipboard.js'

// The larger sections load on demand, so each one is its own chunk.
const SettingsVisuals = defineAsyncComponent(() => import('./settings/SettingsVisuals.vue'))
const SettingsAccount = defineAsyncComponent(() => import('./settings/SettingsAccount.vue'))
const SettingsSystem = defineAsyncComponent(() => import('./settings/SettingsSystem.vue'))
const SettingsUpdates = defineAsyncComponent(() => import('./settings/SettingsUpdates.vue'))
const SettingsCleanup = defineAsyncComponent(() => import('./settings/SettingsCleanup.vue'))
const SettingsPowerSave = defineAsyncComponent(() => import('./settings/SettingsPowerSave.vue'))
const SettingsVpn = defineAsyncComponent(() => import('./settings/SettingsVpn.vue'))
const SettingsRemote = defineAsyncComponent(() => import('./settings/SettingsRemote.vue'))
const SettingsUsenet = defineAsyncComponent(() => import('./settings/SettingsUsenet.vue'))

const props = defineProps({
  systemInfo: { type: Object, default: null },
  hostArch: { type: String, default: '' },
})
const emit = defineEmits(['session', 'updates', 'vpn'])
const route = useRoute()
const installed = useInstalledApps()
// Media accounts come from Seerr, so the Users page goes when Seerr does.
const navigation = computed(() =>
  SETTINGS_GROUPS.map((group) => ({
    ...group,
    items: group.items.filter((item) => item.id !== 'users' || installed('seerr')),
  })),
)
const section = computed(() => resolveSettingsSection(route.params.section))
const currentPage = computed(() => SETTINGS_PAGES.find((page) => page.id === section.value))
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const notice = ref('')
const share = ref({ active: false, url: '', expires_at: null, ttl_hours: 24 })
const errors = ref([])
const copied = ref(false)
const form = ref({
  username: '',
  first_name: '',
  last_name: '',
  email: '',
  timezone: 'UTC',
  log_level: 'INFO',
  puid: 1000,
  pgid: 1000,
  backup_retention: 7,
  backup_schedule: 'daily',
  backup_time: '03:30',
  backup_weekday: 0,
  backup_day_of_month: 1,
  vpn_enabled: false,
  vpn_provider: 'privadovpn',
  vpn_protocol: 'wireguard',
  vpn_config_path: '',
  vpn_config_text: '',
  cloudflare_tunnel_enabled: false,
  cloudflared_auto_update: true,
  cloudflare_tunnel_token: '',
  cloudflare_api_token: '',
  trusted_proxies: '',
  public_app_base_domain: '',
  github_token: '',
  jellyfin_api_key: '',
  seerr_api_key: '',
  update_check_schedule: 'off',
  update_apply_schedule: 'off',
  update_time: '04:00',
  update_weekday: 0,
  update_day_of_month: 1,
  power_save_enabled: false,
  power_save_start: '01:00',
  power_save_end: '07:00',
  power_save_days: '0,1,2,3,4,5,6',
  brand_title: 'AIO Media Server Manager',
  header_logo_only: false,
  accent_color: DEFAULT_ACCENT,
  login_message: '',
})
const timezoneOptions = computed(() => timezoneChoices(form.value.timezone))
const snapshot = ref({})
const backupController = useBackups({ snapshot, error, notice, reload: loadAll })
const vpnLive = ref({})
// Section state lives here, not in the section components, so it survives switching sections.
const visuals = useSettingsVisuals({ form, saving, error, notice, apiRequest, readJson })
const { themePreference, wallpaperPreference, wallpaperImage, applyBrandingPayload, saveLoginMessage } =
  visuals
const remote = useSettingsRemote({ form, error, notice, patchSettings, apiRequest, readJson })
const { tunnelLive, refreshTunnelStatus, refreshHostnames } = remote
const account = useSettingsAccount({ form, saving, error, notice, emit, apiRequest, readJson })
const { applyProfileAvatar } = account
const updatesSettings = useSettingsUpdates({
  snapshot,
  saving,
  error,
  notice,
  loadAll,
  emit,
  preflightReview,
  apiRequest,
  readJson,
})
const vpnSettings = useSettingsVpn({
  form,
  vpnLive,
  saving,
  error,
  notice,
  patchSettings,
  emit,
  apiRequest,
  readJson,
})
const usenetSettings = useSettingsUsenet({ saving, error, notice, apiRequest, readJson })
const { loadUsenet } = usenetSettings
const githubConfigured = ref(false)
const jellyfinConfigured = ref(false)
const seerrConfigured = ref(false)
const widgetDebug = ref(false)
const pwaStandalone = ref(false)
const pwaCanInstall = ref(false)
const pwaIos = ref(false)
let stopPwa = null

function refreshPwaInstall() {
  pwaStandalone.value = isStandaloneDisplay()
  pwaCanInstall.value = canPromptInstall()
  pwaIos.value = isIosDevice()
}

async function installPwaFromSettings() {
  const ok = await promptInstall()
  if (ok) notice.value = t('App installed on this device.')
  refreshPwaInstall()
}

/** The dock is the row of app icons at the bottom of Home; it is not part of Home's grid, so it is switched here. */
async function toggleHomeDock() {
  const hide = !dockHidden.value
  await setDockHidden(hide)
  notice.value = hide ? t('The app dock is hidden on Home.') : t('The app dock shows on Home again.')
}

async function toggleHomepageWidgetDebug() {
  const next = !widgetDebug.value
  widgetDebug.value = next
  try {
    await saveHomepageWidgetDebugToProfile(next)
    notice.value = next ? t('Widget debug enabled on your profile.') : t('Widget debug disabled.')
  } catch (err) {
    widgetDebug.value = !next
    error.value = err?.message || t('Could not save widget debug.')
  }
}

const jellyfinKey = computed(
  () => snapshot.value.homepage_keys?.jellyfin || { configured: jellyfinConfigured.value },
)
const seerrKey = computed(() => snapshot.value.homepage_keys?.seerr || { configured: seerrConfigured.value })

function credentialChip(status) {
  const s = status || {}
  if (s.working) return { label: 'Working', cls: 'is-on' }
  if (s.configured && s.running) return { label: 'Saved, not working', cls: 'is-bad' }
  if (s.configured && s.installed && !s.running) return { label: 'Saved · app stopped', cls: 'is-warn' }
  if (s.configured) return { label: 'Saved', cls: 'is-on' }
  if (s.running) return { label: 'Running, no key', cls: 'is-warn' }
  return { label: 'Not saved', cls: 'is-off' }
}

async function refreshSettings() {
  try {
    const res = await apiRequest('/api/settings')
    if (res.ok) applySettingsPayload(await readJson(res))
  } catch (err) {
    console.error('Settings refresh error:', err)
  }
}

async function saveHomepageKey(field) {
  const value = String(form.value[field] || '').trim()
  if (!value) {
    error.value = t('Paste a key to save it, or use Clear key.')
    notice.value = ''
    return
  }
  await patchSettings({ [field]: value })
}

async function clearHomepageKey(field) {
  await patchSettings({ [field]: '' })
}

function formatBytes(n) {
  const v = Number(n) || 0
  if (!v) return '—'
  if (v < 1024) return `${Math.round(v)} B`
  const units = ['KB', 'MB', 'GB', 'TB']
  let x = v
  let i = -1
  do {
    x /= 1024
    i += 1
  } while (x >= 1024 && i < units.length - 1)
  return `${x >= 10 ? x.toFixed(0) : x.toFixed(1)} ${units[i]}`
}

function applySettingsPayload(data) {
  snapshot.value = data || {}
  form.value.timezone = data.timezone || 'UTC'
  form.value.log_level = data.log_level || 'INFO'
  form.value.puid = data.puid || 1000
  form.value.pgid = data.pgid || 1000
  form.value.backup_retention = data.backup_retention || 7
  form.value.trusted_proxies = data.trusted_proxies || ''
  form.value.public_app_base_domain = data.public_app_base_domain || ''
  const vpn = data.vpn || {}
  vpnLive.value = vpn
  form.value.vpn_enabled = !!vpn.enabled
  form.value.vpn_provider = vpn.provider || 'privadovpn'
  form.value.vpn_protocol = vpn.protocol || 'wireguard'
  form.value.vpn_config_path = vpn.config_path || ''
  form.value.vpn_config_text = ''
  const tunnel = data.cloudflare_tunnel || {}
  tunnelLive.value = tunnel
  form.value.cloudflare_tunnel_enabled = !!tunnel.enabled
  form.value.cloudflared_auto_update = tunnel.auto_update !== false
  form.value.cloudflare_tunnel_token = ''
  githubConfigured.value = !!data.github_token_configured
  form.value.github_token = ''
  jellyfinConfigured.value = !!(data.homepage_keys?.jellyfin?.configured ?? data.jellyfin_api_key_configured)
  form.value.jellyfin_api_key = ''
  seerrConfigured.value = !!(data.homepage_keys?.seerr?.configured ?? data.seerr_api_key_configured)
  form.value.seerr_api_key = ''
  const updates = data.updates || {}
  form.value.update_check_schedule = updates.check_schedule || 'off'
  form.value.update_apply_schedule = updates.apply_schedule || 'off'
  form.value.update_time = updates.time || '04:00'
  form.value.update_weekday = updates.weekday ?? 0
  form.value.update_day_of_month = updates.day_of_month || 1
  form.value.power_save_enabled = !!data.power_save_enabled
  form.value.power_save_start = data.power_save_start || '01:00'
  form.value.power_save_end = data.power_save_end || '07:00'
  form.value.power_save_days = data.power_save_days || '0,1,2,3,4,5,6'
  const bak = data.backups || {}
  form.value.backup_schedule = bak.schedule || 'off'
  form.value.backup_time = bak.time || '03:30'
  form.value.backup_weekday = bak.weekday ?? 0
  form.value.backup_day_of_month = bak.day_of_month || 1
  if (data.branding) applyBrandingPayload(data.branding)
}

/** This build's version, shown under System info (it used to sit under the title in the header). */
const versionText = ref('')
const buildSha = ref('')

async function loadVersion() {
  try {
    const res = await apiRequest('/health')
    if (!res.ok) return
    const health = await readJson(res)
    versionText.value = versionLabel(health)
    buildSha.value = health.git_sha || ''
  } catch (_) {
    /* the version line is optional */
  }
}

async function loadAll() {
  loading.value = true
  error.value = ''
  try {
    const [meRes, setRes, bakRes, diagRes] = await Promise.all([
      apiRequest('/api/auth/me'),
      apiRequest('/api/settings'),
      apiRequest('/api/backups'),
      apiRequest('/api/diagnostics'),
    ])
    if (meRes.ok) {
      const me = await readJson(meRes)
      form.value.username = me.username || 'admin'
      form.value.first_name = me.first_name || ''
      form.value.last_name = me.last_name || ''
      form.value.email = me.email || ''
      applyProfileAvatar(me)
      applyVisualsFromProfile(me)
      themePreference.value = getThemePreference()
      wallpaperPreference.value = getWallpaperPreference()
      wallpaperImage.value = getWallpaperImage()
    }
    if (setRes.ok) applySettingsPayload(await readJson(setRes))
    else error.value = t('Could not load settings.')
    if (bakRes.ok) {
      const bak = await readJson(bakRes)
      backupController.applyPayload(bak)
    }
    if (diagRes.ok) {
      const diag = await readJson(diagRes)
      share.value = diag.share || share.value
      errors.value = diag.errors || []
    }
  } catch (err) {
    error.value = err.message || t('Could not load settings.')
  } finally {
    loading.value = false
  }
}

async function patchSettings(payload) {
  saving.value = true
  error.value = ''
  notice.value = ''
  try {
    const res = await apiRequest('/api/settings', {
      method: 'PATCH',
      body: JSON.stringify(payload),
    })
    const data = await readJson(res)
    if (!res.ok) {
      error.value = apiError(data, t('Could not save settings.'))
      return false
    }
    applySettingsPayload(data)
    const notes = (data.notes && data.notes.join(' ')) || ''
    if (Object.prototype.hasOwnProperty.call(payload, 'vpn_enabled')) {
      emit('vpn', data.vpn)
      if (payload.vpn_enabled && !data.vpn?.tunnel_up) {
        error.value = notes || data.vpn?.last_error || t('VPN tunnel did not come up.')
      } else {
        notice.value = notes || (payload.vpn_enabled ? t('VPN started.') : t('VPN stopped.'))
      }
    } else {
      notice.value = notes || t('Saved.')
    }
    if (Object.prototype.hasOwnProperty.call(payload, 'update_check_schedule')) emit('updates')
    return true
  } catch (err) {
    error.value = err.message || t('Could not save settings.')
    return false
  } finally {
    saving.value = false
  }
}

async function loadStatus() {
  const res = await apiRequest('/api/diagnostics')
  if (!res.ok) return
  const data = await readJson(res)
  share.value = data.share || share.value
  errors.value = data.errors || []
}

async function createShare() {
  saving.value = true
  error.value = ''
  copied.value = false
  try {
    const res = await apiRequest('/api/diagnostics/share', { method: 'POST' })
    const data = await readJson(res)
    if (!res.ok) {
      error.value = apiError(data, t('Could not create debug link.'))
      return
    }
    share.value = {
      active: true,
      url: data.url,
      token: data.token,
      expires_at: data.expires_at,
      ttl_hours: data.ttl_hours,
    }
    await loadStatus()
  } catch (err) {
    error.value = err.message || t('Could not create debug link.')
  } finally {
    saving.value = false
  }
}

async function revokeShare() {
  saving.value = true
  error.value = ''
  try {
    const res = await apiRequest('/api/diagnostics/share', { method: 'DELETE' })
    if (!res.ok) {
      const data = await readJson(res)
      error.value = apiError(data, t('Could not revoke debug link.'))
      return
    }
    share.value = { active: false, url: '', expires_at: null, ttl_hours: 24 }
    copied.value = false
  } catch (err) {
    error.value = err.message || t('Could not revoke debug link.')
  } finally {
    saving.value = false
  }
}

async function setDebugEnabled(enabled) {
  if (enabled === share.value.active) return
  if (enabled) await createShare()
  else await revokeShare()
}

async function copyUrl() {
  if (!share.value.url) return
  error.value = ''
  try {
    await copyText(share.value.url)
    copied.value = true
    notice.value = t('Support share URL copied.')
    setTimeout(() => {
      copied.value = false
    }, 2500)
  } catch (err) {
    // Last resort: select the readonly field so the user can Cmd/Ctrl+C.
    const field = document.getElementById('debug-share-url')
    if (field && typeof field.select === 'function') {
      field.focus()
      field.select()
    }
    error.value = t('Copy failed. The URL is selected — press Cmd/Ctrl+C.')
  }
}

function formatExpiry(iso) {
  if (!iso) return ''
  try {
    return new Date(iso).toLocaleString(regionLocale())
  } catch (err) {
    return iso
  }
}

function formatWhen(ts) {
  if (!ts) return '—'
  const ms = ts > 1e12 ? ts : ts * 1000
  return new Date(ms).toLocaleString(regionLocale())
}

provide('settings', {
  form,
  snapshot,
  saving,
  error,
  notice,
  patchSettings,
  formatBytes,
  formatWhen,
  timezoneOptions,
  versionText,
  buildSha,
  githubConfigured,
  vpnLive,
  visuals,
  remote,
  account,
  updates: updatesSettings,
  vpn: vpnSettings,
  usenet: usenetSettings,
})

watch(section, (s, prev) => {
  error.value = ''
  notice.value = ''
  if (prev && ['vpn', 'remote', 'homepage', 'integrations', 'visuals'].includes(s)) refreshSettings()
  if (s === 'remote' || s === 'vpn') {
    refreshTunnelStatus()
    refreshHostnames()
  }
  if (s === 'usenet') loadUsenet()
})

onMounted(() => {
  loadVersion()
  widgetDebug.value = readHomepageWidgetDebug()
  refreshPwaInstall()
  stopPwa = subscribePwaInstall(refreshPwaInstall)
  loadAll()
  if (section.value === 'remote') {
    refreshTunnelStatus()
    refreshHostnames()
  }
  if (section.value === 'usenet') loadUsenet()
})
onBeforeUnmount(() => {
  if (stopPwa) stopPwa()
})
</script>

<template>
  <PreflightReview ref="preflightReview" />
  <section class="settings-page animate-fade" :aria-label="$t('Settings')">
    <SettingsSidebar :section="section" :navigation="navigation" />
    <div class="settings-content material-content">
      <header class="settings-header">
        <h2 class="section-title">{{ $t(currentPage.label) }}</h2>
        <p class="section-subtitle">{{ $t(currentPage.description) }}</p>
      </header>
      <div v-if="error || notice" class="settings-feedback">
        <div v-if="error" class="ui-alert ui-alert-error" role="alert">{{ error }}</div>
        <p v-if="notice" class="share-meta" role="status">{{ notice }}</p>
      </div>

      <SettingsVisuals v-if="section === 'visuals'" />

      <SettingsAccount v-else-if="section === 'account'" />

      <SettingsSystem v-else-if="section === 'system'" :system-info="systemInfo" :host-arch="hostArch" />

      <SettingsUpdates v-else-if="section === 'updates'" />

      <BackupSettings
        v-else-if="section === 'backups'"
        :controller="backupController"
        :form="form"
        :snapshot="snapshot"
        :saving="saving"
        :format-bytes="formatBytes"
        :format-when="formatWhen"
        @save="patchSettings"
      />

      <SettingsCleanup v-else-if="section === 'cleanup'" />

      <SettingsPowerSave v-else-if="section === 'power-save'" />

      <SettingsVpn v-else-if="section === 'vpn'" />
      <SettingsRemote v-else-if="section === 'remote'" />

      <SupportSettings v-else-if="section === 'support'" administrator />

      <MediaUsersSettings v-else-if="section === 'users' && installed('seerr')" />

      <NotificationSettings v-else-if="section === 'notifications'" />

      <SettingsUsenet v-else-if="section === 'usenet'" />
      <template v-else-if="section === 'homepage'">
        <div class="glass-card settings-card">
          <div class="settings-card-head">
            <h3>{{ $t('Sign-in welcome message') }}</h3>
            <p>{{ $t('Shown on the sign-in screen under the logo. Leave it empty to hide the line.') }}</p>
          </div>
          <form class="form-stack" @submit.prevent="saveLoginMessage">
            <label class="ui-field"
              >{{ $t('Personal message') }}
              <textarea
                v-model="form.login_message"
                class="ui-input"
                maxlength="280"
                rows="3"
                :placeholder="$t('Welcome home')"
              />
            </label>
            <button type="submit" class="ui-btn ui-btn-primary" :disabled="saving">
              {{ saving ? $t('Saving…') : $t('Save message') }}
            </button>
          </form>
        </div>
        <div class="glass-card settings-card">
          <div class="settings-card-head">
            <h3>{{ $t('App dock') }}</h3>
            <p>
              {{
                $t(
                  'The row of app icons at the bottom of Home. Arrange the rest of Home with the layout button in the page tabs.',
                )
              }}
            </p>
          </div>
          <div class="ui-switch-row">
            <div class="ui-switch-copy">
              <strong>{{ $t('Show the app dock on Home') }}</strong>
              <span>{{ $t('Saved on your profile, for every screen size.') }}</span>
            </div>
            <button
              type="button"
              class="ui-switch"
              role="switch"
              :aria-label="$t('Show the app dock on Home')"
              :aria-checked="dockHidden ? 'false' : 'true'"
              @click="toggleHomeDock"
            >
              <span class="ui-switch-thumb"></span>
            </button>
          </div>
        </div>
      </template>
      <template v-else-if="section === 'integrations'">
        <IntegrationCheck />
        <RecommendedSettings />
        <TvConnections />
        <HomeyConnections />
        <div v-if="installed('jellyfin')" class="glass-card settings-card">
          <div class="settings-card-head">
            <h3>{{ $t('Jellyfin API key') }}</h3>
            <p>
              {{
                $t(
                  'Home → Recently added uses this key. Create one in Jellyfin Dashboard → API Keys (or paste the access token). Paste a new key to replace it.',
                )
              }}
            </p>
          </div>
          <div class="setting-status">
            <span class="setting-chip" :class="credentialChip(jellyfinKey).cls">{{
              $t(credentialChip(jellyfinKey).label)
            }}</span>
          </div>
          <p class="share-meta">
            {{
              jellyfinKey.detail ||
              (jellyfinKey.configured
                ? $t('A Jellyfin API key is saved.')
                : $t('No Jellyfin API key saved yet.'))
            }}
          </p>
          <form class="form-stack" @submit.prevent="saveHomepageKey('jellyfin_api_key')">
            <label class="ui-field"
              >{{ $t('API key') }}
              <input
                v-model="form.jellyfin_api_key"
                type="password"
                class="ui-input font-mono"
                autocomplete="off"
                :placeholder="
                  jellyfinKey.configured ? $t('Saved — paste a new key to replace') : $t('Paste API key')
                "
              />
            </label>
            <div class="share-row">
              <button type="submit" class="ui-btn ui-btn-primary" :disabled="saving">
                {{ $t('Save API key') }}
              </button>
              <button
                v-if="jellyfinKey.configured"
                type="button"
                class="ui-btn ui-btn-ghost"
                :disabled="saving"
                @click="clearHomepageKey('jellyfin_api_key')"
              >
                {{ $t('Clear key') }}
              </button>
            </div>
          </form>
        </div>
        <div v-if="installed('seerr')" class="glass-card settings-card">
          <div class="settings-card-head">
            <h3>{{ $t('Seerr API key') }}</h3>
            <p>
              {{
                $t(
                  "Home search and requests use this key. The manager reads it from Seerr's settings.json when it can; otherwise copy it from Seerr Settings → General. Paste a new key to replace it.",
                )
              }}
            </p>
          </div>
          <div class="setting-status">
            <span class="setting-chip" :class="credentialChip(seerrKey).cls">{{
              $t(credentialChip(seerrKey).label)
            }}</span>
          </div>
          <p class="share-meta">
            {{
              seerrKey.detail ||
              (seerrKey.configured ? $t('A Seerr API key is saved.') : $t('No Seerr API key saved yet.'))
            }}
          </p>
          <form class="form-stack" @submit.prevent="saveHomepageKey('seerr_api_key')">
            <label class="ui-field"
              >{{ $t('API key') }}
              <input
                v-model="form.seerr_api_key"
                type="password"
                class="ui-input font-mono"
                autocomplete="off"
                :placeholder="
                  seerrKey.configured ? $t('Saved — paste a new key to replace') : $t('Paste API key')
                "
              />
            </label>
            <div class="share-row">
              <button type="submit" class="ui-btn ui-btn-primary" :disabled="saving">
                {{ $t('Save API key') }}
              </button>
              <button
                v-if="seerrKey.configured"
                type="button"
                class="ui-btn ui-btn-ghost"
                :disabled="saving"
                @click="clearHomepageKey('seerr_api_key')"
              >
                {{ $t('Clear key') }}
              </button>
            </div>
          </form>
        </div>
      </template>

      <template v-else-if="section === 'diagnostics'">
        <div class="glass-card settings-card">
          <div class="settings-card-head">
            <h3>{{ $t('Widget troubleshooting') }}</h3>
            <p>
              {{
                $t(
                  'Show empty calendar, downloads, and recently added tiles plus per-source skip notes. Saved on your profile. API keys are never shown.',
                )
              }}
            </p>
          </div>
          <div class="ui-switch-row">
            <div class="ui-switch-copy">
              <strong>{{ $t('Explain empty widgets') }}</strong>
              <span
                >{{ $t('When on, Home explains why a widget is empty or failing. You can also add') }}
                <code>?debug=1</code> {{ $t('to the Home URL.') }}</span
              >
            </div>
            <button
              type="button"
              class="ui-switch"
              role="switch"
              :aria-checked="widgetDebug ? 'true' : 'false'"
              @click="toggleHomepageWidgetDebug"
            >
              <span class="ui-switch-thumb"></span>
            </button>
          </div>
        </div>
        <div class="glass-card settings-card">
          <div class="settings-card-head">
            <h3>{{ $t('Temporary support access') }}</h3>
            <p>
              {{
                $t(
                  'Capture recent errors behind a time-limited URL for support. Secrets are redacted. The link expires after',
                )
              }}
              {{ share.ttl_hours || 24 }}
              {{
                $t(
                  'hours. Host dumps and process logs use the same switch, except from localhost which is always allowed for troubleshooting.',
                )
              }}
            </p>
          </div>
          <div class="ui-switch-row">
            <div class="ui-switch-copy">
              <strong>{{ $t('Support share URL') }}</strong>
              <span>{{ $t('When on, a time-limited link is available for support.') }}</span>
            </div>
            <button
              type="button"
              class="ui-switch"
              role="switch"
              :aria-checked="share.active ? 'true' : 'false'"
              :disabled="loading || saving"
              @click="setDebugEnabled(!share.active)"
            >
              <span class="ui-switch-thumb"></span>
            </button>
          </div>
          <div v-if="share.active && share.url" class="share-box">
            <label class="ui-field" for="debug-share-url">{{ $t('Share URL') }}</label>
            <div class="share-row">
              <input id="debug-share-url" class="ui-input font-mono" :value="share.url" readonly />
              <button type="button" class="ui-btn ui-btn-ghost" @click="copyUrl">
                {{ copied ? $t('Copied') : $t('Copy') }}
              </button>
            </div>
            <p class="share-meta font-mono">{{ $t('Expires') }} {{ formatExpiry(share.expires_at) }}</p>
          </div>
        </div>
        <div class="glass-card settings-card">
          <div class="settings-card-head">
            <h3>{{ $t('Recent errors') }}</h3>
            <p>
              {{ $t('Last captured ERROR+ events. Shown from localhost, or while Support share is on.') }}
            </p>
          </div>
          <div v-if="!errors.length" class="share-idle">
            {{
              share.active
                ? $t('No errors captured since startup.')
                : $t('Turn on Support share, or open Settings from localhost, to view captured errors.')
            }}
          </div>
          <pre v-else class="error-log font-mono">{{
            errors.map((e) => `[${e.timestamp}] ${e.level} ${e.source}\n${e.message}`).join('\n\n')
          }}</pre>
        </div>
      </template>
      <template v-else-if="section === 'about'">
        <div class="glass-card settings-card">
          <div class="settings-card-head">
            <h3>{{ $t('Install on this device') }}</h3>
            <p>{{ $t('Add the manager to the home screen like a phone or tablet app.') }}</p>
          </div>
          <p v-if="pwaStandalone" class="share-idle">
            {{ $t('This browser is already running as an installed app.') }}
          </p>
          <template v-else>
            <button
              v-if="pwaCanInstall"
              type="button"
              class="ui-btn ui-btn-primary"
              @click="installPwaFromSettings"
            >
              {{ $t('Install app') }}
            </button>
            <p v-else-if="pwaIos" class="share-idle">
              {{ $t('iPhone/iPad: open this page in Safari, tap Share, then Add to Home Screen.') }}
            </p>
            <p v-else class="share-idle">
              {{
                $t(
                  'Chrome or Edge: menu → Install app / Add to Home Screen. Android’s install prompt needs HTTPS (Cloudflare Tunnel or a reverse proxy). On a plain LAN HTTP URL, use the browser menu if Install is offered.',
                )
              }}
            </p>
          </template>
        </div>
        <div class="glass-card settings-card">
          <div class="settings-card-head">
            <h3>{{ $t('Donate') }}</h3>
            <p>{{ $t('🤖 AI writes some code. I break it. We fix it together.') }}</p>
          </div>
          <p class="share-idle">
            {{
              $t(
                'Can’t spare a few bucks? Drop a star on GitHub instead. It feeds the ego, and that’s almost as good.',
              )
            }}
          </p>
          <div class="account-donate-actions">
            <a
              class="ui-btn"
              href="https://www.paypal.com/donate/?business=P8CTXW8ER3PBY&no_recurring=0&item_name=Sponsor+My+Next+Bug&currency_code=EUR"
              target="_blank"
              rel="noopener noreferrer"
              >{{ $t('PayPal') }}</a
            >
            <a class="ui-btn" href="https://ko-fi.com/qballjos" target="_blank" rel="noopener noreferrer">{{
              $t('Ko-fi')
            }}</a>
          </div>
        </div>
      </template>
    </div>
  </section>
</template>

<style scoped src="./settingsPanel.css"></style>
<style scoped src="./settings/settingsForms.css"></style>
