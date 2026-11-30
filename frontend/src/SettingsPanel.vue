<script setup>
import AppearancePreview from './settings/AppearancePreview.vue'
import StreamingSettings from './settings/StreamingSettings.vue'
import { useI18n } from 'vue-i18n'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { resolveSettingsSection, SETTINGS_PAGES } from './settingsNavigation.js'
import SettingsSidebar from './SettingsSidebar.vue'
import IntegrationCheck from './IntegrationCheck.vue'
import BackupSettings from './settings/BackupSettings.vue'
import TwoFactorSettings from './settings/TwoFactorSettings.vue'
import PasskeySettings from './settings/PasskeySettings.vue'
import { useBackups } from './composables/useBackups.js'
import SupportSettings from './settings/SupportSettings.vue'
import MediaUsersSettings from './settings/MediaUsersSettings.vue'
import NotificationSettings from './settings/NotificationSettings.vue'
import PreflightReview from './PreflightReview.vue'
const { t } = useI18n()
const preflightReview = ref(null)
import { apiError, apiRequest, readJson } from './api.js'
import { readHomepageWidgetDebug } from './homepageDebug.js'
import { versionLabel } from './statusChips.js'
import { formatUptime } from './format.js'
import { dockHidden, setDockHidden } from './homeLayout.js'
import VpnConfigFields from './VpnConfigFields.vue'
import UiSelect from './UiSelect.vue'
import { timezoneChoices } from './timezones.js'
import TvConnections from './TvConnections.vue'
import HomeyConnections from './HomeyConnections.vue'
import LanguageSelect from './LanguageSelect.vue'
import {
  canPromptInstall,
  isIosDevice,
  isStandaloneDisplay,
  promptInstall,
  subscribePwaInstall,
} from './pwaInstall.js'
import {
  THEME_OPTIONS,
  getThemePreference,
} from './theme.js'
import {
  WALLPAPER_OPTIONS,
  getWallpaperPreference,
  getWallpaperImage,
  wallpaperCss,
} from './background.js'
import { GLASS_DEFAULTS, GLASS_RANGES, applyGlass, glass } from './glass.js'
import { THEMES } from './themes.js'
import { DISPLAY_SIZES, displaySize, setDisplaySize } from './displaySize.js'
import {
  saveThemeToProfile,
  saveWallpaperToProfile,
  uploadWallpaperToProfile,
  removeWallpaperFromProfile,
  saveHomepageWidgetDebugToProfile,
  saveGlassToProfile,
  applyVisualsFromProfile,
} from './visualsProfile.js'
import {
  ACCENT_PRESETS,
  DEFAULT_ACCENT,
  applyBranding,
  squareIconPng,
} from './branding.js'
import { copyText } from './clipboard.js'

const props = defineProps({
  systemInfo: { type: Object, default: null },
  hostArch: { type: String, default: '' }
})
const emit = defineEmits(['session', 'updates', 'vpn'])
const route = useRoute()
const section = computed(() => resolveSettingsSection(route.params.section))
const currentPage = computed(() => SETTINGS_PAGES.find(page => page.id === section.value))
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const notice = ref('')
const USENET_CLIENTS = { sabnzbd: 'SABnzbd', nzbget: 'NZBGet' }
const usenet = ref({ server: null, clients: [] })
const usenetForm = ref({ host: '', port: 563, ssl: true, username: '', password: '', connections: 8 })
const usenetClientNames = computed(() => (usenet.value.clients || []).map((name) => USENET_CLIENTS[name] || name))
const share = ref({ active: false, url: '', expires_at: null, ttl_hours: 24 })
const errors = ref([])
const copied = ref(false)
const passwordForm = ref({ current_password: '', new_password: '', confirm_password: '' })
const passwordSaving = ref(false)
const passkeyRevision = ref(0)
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
  brand_title: 'AIO Media Server Manager',
  header_logo_only: false,
  accent_color: DEFAULT_ACCENT,
  login_message: '',
})
const timezoneOptions = computed(() => timezoneChoices(form.value.timezone))
const branding = ref({
  title: 'AIO Media Server Manager',
  accent_color: DEFAULT_ACCENT,
  default_accent: DEFAULT_ACCENT,
  accent_custom: false,
  slots: {},
})
const brandUploading = ref('')
const profileAvatar = ref({
  avatar_url: null,
  has_avatar: false,
  recommended: '512 × 512 px (square)',
  help: 'Shown in the top bar instead of your username initial.',
})
const avatarUploading = ref(false)
const snapshot = ref({})
const backupController = useBackups({ snapshot, error, notice, reload: loadAll })
const vpnLive = ref({})
const vpnBusy = ref(false)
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

const githubConfigured = ref(false)
const jellyfinConfigured = ref(false)
const seerrConfigured = ref(false)
const widgetDebug = ref(false)
const pwaStandalone = ref(false)
const pwaCanInstall = ref(false)
const pwaIos = ref(false)
const themePreference = ref(getThemePreference())
const wallpaperPreference = ref(getWallpaperPreference())
const wallpaperImage = ref(getWallpaperImage())
const wallpaperBusy = ref(false)
const wallpaperFileInput = ref(null)
let stopPwa = null

function refreshPwaInstall() {
  pwaStandalone.value = isStandaloneDisplay()
  pwaCanInstall.value = canPromptInstall()
  pwaIos.value = isIosDevice()
}

function chooseTheme(pref) {
  error.value = ''
  saveThemeToProfile(pref)
    .then(() => {
      themePreference.value = getThemePreference()
      notice.value = t('Theme set to {theme}.', { theme: t(THEME_OPTIONS.find(([value]) => value === themePreference.value)?.[1] || themePreference.value) })
    })
    .catch((err) => {
      error.value = err?.message || t('Could not save theme.')
    })
}

function chooseWallpaper(pref) {
  error.value = ''
  saveWallpaperToProfile(pref)
    .then(() => {
      wallpaperPreference.value = getWallpaperPreference()
      wallpaperImage.value = getWallpaperImage()
      notice.value = wallpaperPreference.value === 'personal' ? t('Using your own image.') : t('Background set to {background}.', { background: t(WALLPAPER_OPTIONS.find(([value]) => value === wallpaperPreference.value)?.[1] || wallpaperPreference.value) })
    })
    .catch((err) => {
      error.value = err?.message || t('Could not save background.')
    })
}

const themeBusy = ref('')
const themesExpanded = ref(false)
/** The card art: the night version with a diagonal slice of the day version; the dots are accent, night panel, day panel, warning. */
function themeArt(theme, tone) {
  return { background: wallpaperCss(theme.wallpaper, tone === 'day' ? 'light' : 'dark') }
}
function themeDots(theme) {
  return [theme.accent, '#121628', '#ffffff', '#f59e0b']
}
const activeTheme = computed(() => THEMES.find((theme) => theme.wallpaper === wallpaperPreference.value)?.id || '')
async function applyTheme(theme) {
  error.value = ''
  themeBusy.value = theme.id
  try {
    await saveThemeToProfile(theme.mode)
    await saveWallpaperToProfile(theme.wallpaper)
    await saveAccentColor(theme.accent)
    await saveGlassToProfile(theme.glass).catch(() => {})
    themePreference.value = getThemePreference()
    wallpaperPreference.value = getWallpaperPreference()
    wallpaperImage.value = getWallpaperImage()
    notice.value = t('Theme set to {theme}.', { theme: t(theme.name) })
  } catch (err) {
    error.value = err?.message || t('Could not apply the theme.')
  } finally {
    themePreference.value = getThemePreference()
    wallpaperPreference.value = getWallpaperPreference()
    wallpaperImage.value = getWallpaperImage()
    themeBusy.value = ''
  }
}

const customArt = computed(() =>
  wallpaperImage.value ? { background: `url("${wallpaperImage.value}") center / cover no-repeat` } : undefined,
)

// Sliders: transparency is shown the way people think of it (more = clearer), stored as alpha.
const GLASS_SLIDERS = [
  { key: 'alpha', label: 'Transparency', hint: 'How much of the wallpaper shows through the glass controls.', min: 1 - GLASS_RANGES.alpha[1], max: 1 - GLASS_RANGES.alpha[0], step: 0.01, get: () => 1 - glass.value.alpha, set: (v) => ({ alpha: 1 - v }), fmt: (v) => `${Math.round(v * 100)}%` },
  { key: 'blur', label: 'Blur', hint: 'How soft the wallpaper is behind the glass.', min: GLASS_RANGES.blur[0], max: GLASS_RANGES.blur[1], step: 1, get: () => glass.value.blur, set: (v) => ({ blur: v }), fmt: (v) => `${Math.round(v)} px` },
  { key: 'depth', label: 'Depth', hint: 'Parallax and shadow strength; 0 keeps the wallpaper still.', min: GLASS_RANGES.depth[0], max: GLASS_RANGES.depth[1], step: 0.05, get: () => glass.value.depth, set: (v) => ({ depth: v }), fmt: (v) => `${Number(v).toFixed(2)}×` },
  { key: 'wallpaperBlur', label: 'Wallpaper blur', hint: 'How much a photo wallpaper is softened; 0 shows it sharp. Drawn wallpapers stay crisp.', min: GLASS_RANGES.wallpaperBlur[0], max: GLASS_RANGES.wallpaperBlur[1], step: 1, get: () => glass.value.wallpaperBlur, set: (v) => ({ wallpaperBlur: v }), fmt: (v) => `${Math.round(v)} px` },
]
let glassTimer = 0
function tuneGlass(row, value) {
  chooseGlass(row.set(Number(value)))
}
function chooseGlass(values) {
  applyGlass(values)
  clearTimeout(glassTimer)
  // The browser applies and remembers the values at once; the profile write is best-effort.
  glassTimer = setTimeout(() => saveGlassToProfile(glass.value).catch(() => { error.value = t('Could not save visual preferences.') }), 500)
}
function resetGlass() {
  clearTimeout(glassTimer)
  saveGlassToProfile(GLASS_DEFAULTS).catch(() => {})
}

async function onWallpaperFileChange(event) {
  const input = event?.target
  const file = input?.files?.[0]
  if (!file) return
  wallpaperBusy.value = true
  error.value = ''
  try {
    await uploadWallpaperToProfile(file)
    wallpaperPreference.value = getWallpaperPreference()
    wallpaperImage.value = getWallpaperImage()
    notice.value = t('Personal background saved to your profile.')
  } catch (err) {
    error.value = err?.message || t('Could not save background image.')
  } finally {
    wallpaperBusy.value = false
    if (input) input.value = ''
  }
}

function removeWallpaperImage() {
  error.value = ''
  removeWallpaperFromProfile()
    .then(() => {
      wallpaperImage.value = ''
      wallpaperPreference.value = getWallpaperPreference()
      notice.value = t('Personal background image removed.')
    })
    .catch((err) => {
      error.value = err?.message || t('Could not remove background image.')
    })
}

function applyBrandingPayload(data) {
  const payload = data || {}
  branding.value = {
    title: payload.title || 'AIO Media Server Manager',
    accent_color: payload.accent_color || DEFAULT_ACCENT,
    default_accent: payload.default_accent || DEFAULT_ACCENT,
    accent_custom: !!payload.accent_custom,
    slots: payload.slots || {},
  }
  form.value.brand_title = branding.value.title
  form.value.header_logo_only = payload.header_logo_only === true
  form.value.accent_color = branding.value.accent_color
  form.value.login_message = payload.login_message || ''
  applyBranding(payload)
}

function normalizeAccentInput(value) {
  let text = String(value || '').trim()
  if (!text) return DEFAULT_ACCENT
  if (!text.startsWith('#')) text = `#${text}`
  return text.toLowerCase()
}

async function saveLoginMessage() {
  saving.value = true
  error.value = ''
  notice.value = ''
  try {
    const res = await apiRequest('/api/branding', {
      method: 'PATCH',
      body: JSON.stringify({ login_message: form.value.login_message || '' }),
    })
    const data = await readJson(res)
    if (!res.ok) {
      error.value = apiError(data, t('Could not save login message.'))
      return
    }
    applyBrandingPayload(data)
    notice.value = form.value.login_message.trim()
      ? t('Login message saved.')
      : t('Login message cleared.')
  } catch (err) {
    error.value = err.message || t('Could not save login message.')
  } finally {
    saving.value = false
  }
}

async function saveBrandTitle() {
  saving.value = true
  error.value = ''
  notice.value = ''
  try {
    const res = await apiRequest('/api/branding', {
      method: 'PATCH',
      body: JSON.stringify({ title: form.value.brand_title, header_logo_only: form.value.header_logo_only }),
    })
    const data = await readJson(res)
    if (!res.ok) {
      error.value = apiError(data, t('Could not save title.'))
      return
    }
    applyBrandingPayload(data)
    notice.value = t('Brand title saved.')
  } catch (err) {
    error.value = err.message || t('Could not save title.')
  } finally {
    saving.value = false
  }
}

async function saveAccentColor(next) {
  const raw = String(next != null ? next : (form.value.accent_color || '')).trim()
  const reset = !raw || raw.toLowerCase() === 'default'
  let accent = DEFAULT_ACCENT
  if (!reset) {
    accent = normalizeAccentInput(raw)
    if (!/^#[0-9a-f]{6}$/.test(accent)) {
      error.value = t('Accent must be a hex color like #f97316.')
      return
    }
  }
  form.value.accent_color = accent
  saving.value = true
  error.value = ''
  notice.value = ''
  try {
    const res = await apiRequest('/api/branding', {
      method: 'PATCH',
      body: JSON.stringify({ accent_color: reset ? 'default' : accent }),
    })
    const data = await readJson(res)
    if (!res.ok) {
      error.value = apiError(data, t('Could not save accent color.'))
      return
    }
    applyBrandingPayload(data)
    notice.value = reset ? t('Accent color reset to default.') : t('Accent color saved.')
  } catch (err) {
    error.value = err.message || t('Could not save accent color.')
  } finally {
    saving.value = false
  }
}

function resetAccentColor() {
  return saveAccentColor('default')
}

async function uploadBrandSlot(slot, event) {
  const file = event?.target?.files?.[0]
  if (!file) return
  brandUploading.value = slot
  error.value = ''
  notice.value = ''
  try {
    // The favicon is also the iPhone home-screen and installed-app icon: store it as a sharp 512 px PNG.
    const body = slot === 'favicon' ? await squareIconPng(file).catch(() => file) : file
    const res = await apiRequest(`/api/branding/${slot}`, {
      method: 'PUT',
      headers: { 'Content-Type': body.type || 'application/octet-stream' },
      body,
    })
    const data = await readJson(res)
    if (!res.ok) {
      error.value = apiError(data, t('Could not upload image.'))
      return
    }
    applyBrandingPayload(data)
    notice.value = t('{image} updated.', { image: t(branding.value.slots?.[slot]?.label || 'Image') })
  } catch (err) {
    error.value = err.message || t('Could not upload image.')
  } finally {
    brandUploading.value = ''
    if (event?.target) event.target.value = ''
  }
}

async function resetBrandSlot(slot) {
  brandUploading.value = slot
  error.value = ''
  notice.value = ''
  try {
    const res = await apiRequest(`/api/branding/${slot}`, { method: 'DELETE' })
    const data = await readJson(res)
    if (!res.ok) {
      error.value = apiError(data, t('Could not reset image.'))
      return
    }
    applyBrandingPayload(data)
    notice.value = t('{image} reset to default.', { image: t(data.slots?.[slot]?.label || 'Image') })
  } catch (err) {
    error.value = err.message || t('Could not reset image.')
  } finally {
    brandUploading.value = ''
  }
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

const jellyfinKey = computed(() => snapshot.value.homepage_keys?.jellyfin || { configured: jellyfinConfigured.value })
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
    if (t.process && t.process !== 'running' && t.process !== 'starting' && i >= 2) return
    await new Promise((r) => setTimeout(r, delayMs))
  }
}

async function saveCloudflare() {
  const ok = await patchSettings({
    cloudflare_tunnel_enabled: form.value.cloudflare_tunnel_enabled,
    cloudflare_tunnel_token: form.value.cloudflare_tunnel_token || undefined,
    trusted_proxies: form.value.trusted_proxies,
    public_app_base_domain: form.value.public_app_base_domain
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
      subdomain: String(row.subdomain || row.default_subdomain || row.name).trim().toLowerCase(),
      enabled: !!row.enabled,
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

const metrics = computed(() => props.systemInfo?.metrics || {})
const diskRemaining = computed(() => {
  const disk = metrics.value.disk || {}
  if (disk.free != null) return Number(disk.free) || 0
  const total = Number(disk.total) || 0
  const used = Number(disk.used) || 0
  return Math.max(0, total - used)
})
const storage = computed(() => snapshot.value.storage || props.systemInfo?.storage || {})
const transcoding = computed(() => props.systemInfo?.transcoding || {})
const storageRows = computed(() =>
  Object.entries(storage.value).map(([label, info]) => ({ label, ...info }))
)
const hardlinks = computed(() => {
  const flag = storage.value?.download_dir?.hardlinks_supported
  if (flag === undefined) return null
  return flag !== false
})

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

const STORAGE_LABELS = { config_dir: 'Configuration', download_dir: 'Downloads', media_dir: 'Media' }
const ARCH_NAMES = { x86_64: 'x86_64 (amd64)', amd64: 'x86_64 (amd64)', aarch64: 'aarch64 (arm64)', arm64: 'aarch64 (arm64)' }
const LOG_LEVELS = [
  { value: 'DEBUG', label: 'Debug' },
  { value: 'INFO', label: 'Info' },
  { value: 'WARNING', label: 'Warning' },
  { value: 'ERROR', label: 'Error' },
]

function prettyLabel(key) {
  const known = STORAGE_LABELS[key]
  return known ? t(known) : String(key || '').replace(/_/g, ' ')
}

function archName(arch) {
  const raw = String(arch || '').toLowerCase()
  return ARCH_NAMES[raw] || raw || '—'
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
      apiRequest('/api/diagnostics')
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
      body: JSON.stringify(payload)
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

async function toggleVpn() {
  if (saving.value || vpnBusy.value) return
  saving.value = true
  const next = !form.value.vpn_enabled
  form.value.vpn_enabled = next
  const ok = await patchSettings({ vpn_enabled: next })
  if (!ok) form.value.vpn_enabled = !next
}

async function loadUsenet() {
  try {
    const res = await apiRequest('/api/usenet')
    if (!res.ok) return
    const data = await readJson(res)
    usenet.value = data
    if (data.server) usenetForm.value = { ...usenetForm.value, ...data.server, password: '' }
    if (data.imported_from) notice.value = t('Usenet server taken over from {app}.', { app: USENET_CLIENTS[data.imported_from] || data.imported_from })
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
  return t('Usenet server saved. {apps} could not be reached and gets it on its next start.', { apps: later.join(t(' and ')) })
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

async function saveVpn() {
  // Do not resend vpn_enabled here — that would stop qBittorrent/Prowlarr and
  // bounce the tunnel. Enable/disable is only via the switch (toggleVpn).
  const payload = {
    vpn_provider: form.value.vpn_provider,
    vpn_protocol: form.value.vpn_protocol,
    vpn_config_path: form.value.vpn_config_path
  }
  if (form.value.vpn_config_text) payload.vpn_config_text = form.value.vpn_config_text
  await patchSettings(payload)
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
      error.value = apiError(data, t(action === 'start' ? 'Could not start VPN.' : action === 'restart' ? 'Could not restart VPN.' : 'Could not stop VPN.'))
      return
    }
    vpnLive.value = data
    form.value.vpn_enabled = !!data.enabled
    emit('vpn', data)
    const apps = (data.started_apps || []).join(', ')
    if (action === 'start' || action === 'restart') {
      if (data.tunnel_up) {
        notice.value = apps
          ? (action === 'restart' ? t('VPN restarted. Started {apps} on the tunnel.', { apps }) : t('VPN started. Started {apps} on the tunnel.', { apps }))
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
    error.value = err.message || t(action === 'start' ? 'Could not start VPN.' : action === 'restart' ? 'Could not restart VPN.' : 'Could not stop VPN.')
  } finally {
    vpnBusy.value = false
  }
}

function applyProfileAvatar(data) {
  const payload = data || {}
  profileAvatar.value = {
    avatar_url: payload.avatar_url || null,
    has_avatar: !!payload.has_avatar || !!payload.avatar_url,
    recommended: payload.recommended || '512 × 512 px (square)',
    help:
      payload.help ||
      'Shown in the top bar instead of your username initial.',
  }
}

async function uploadProfileAvatar(event) {
  const file = event?.target?.files?.[0]
  if (!file) return
  avatarUploading.value = true
  error.value = ''
  notice.value = ''
  try {
    const res = await apiRequest('/api/auth/avatar', {
      method: 'PUT',
      headers: { 'Content-Type': file.type || 'application/octet-stream' },
      body: file,
    })
    const data = await readJson(res)
    if (!res.ok) {
      error.value = apiError(data, t('Could not upload profile image.'))
      return
    }
    applyProfileAvatar(data)
    emit('session', data)
    notice.value = t('Profile image updated.')
  } catch (err) {
    error.value = err.message || t('Could not upload profile image.')
  } finally {
    avatarUploading.value = false
    if (event?.target) event.target.value = ''
  }
}

async function resetProfileAvatar() {
  avatarUploading.value = true
  error.value = ''
  notice.value = ''
  try {
    const res = await apiRequest('/api/auth/avatar', { method: 'DELETE' })
    const data = await readJson(res)
    if (!res.ok) {
      error.value = apiError(data, t('Could not remove profile image.'))
      return
    }
    applyProfileAvatar(data)
    emit('session', { ...data, avatar_url: null })
    notice.value = t('Profile image removed.')
  } catch (err) {
    error.value = err.message || t('Could not remove profile image.')
  } finally {
    avatarUploading.value = false
  }
}

async function saveAccount() {
  saving.value = true
  error.value = ''
  notice.value = ''
  try {
    const body = {
      username: form.value.username,
      first_name: form.value.first_name,
      last_name: form.value.last_name,
      email: form.value.email
    }
    const res = await apiRequest('/api/auth/profile', {
      method: 'PATCH',
      body: JSON.stringify(body)
    })
    const data = await readJson(res)
    if (!res.ok) {
      error.value = apiError(data, t('Could not update account.'))
      return
    }
    if (data.avatar_url !== undefined) applyProfileAvatar(data)
    emit('session', data)
    notice.value = t('Account updated.')
  } catch (err) {
    error.value = err.message || t('Could not update account.')
  } finally {
    saving.value = false
  }
}

async function savePassword() {
  error.value = ''
  notice.value = ''
  if (passwordForm.value.new_password !== passwordForm.value.confirm_password) {
    error.value = t('New passwords do not match.')
    return
  }
  passwordSaving.value = true
  try {
    const res = await apiRequest('/api/auth/account', {
      method: 'PATCH',
      body: JSON.stringify({
        current_password: passwordForm.value.current_password,
        new_password: passwordForm.value.new_password,
      }),
    })
    const data = await readJson(res)
    if (!res.ok) {
      error.value = apiError(data, t('Could not change password.'))
      return
    }
    passwordForm.value = { current_password: '', new_password: '', confirm_password: '' }
    emit('session', data)
    notice.value = t('Password changed.')
  } catch (err) {
    error.value = err.message || t('Could not change password.')
  } finally {
    passwordSaving.value = false
  }
}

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
      ttl_hours: data.ttl_hours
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
    setTimeout(() => { copied.value = false }, 2500)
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
    return new Date(iso).toLocaleString()
  } catch (err) {
    return iso
  }
}

function formatWhen(ts) {
  if (!ts) return '—'
  const ms = ts > 1e12 ? ts : ts * 1000
  return new Date(ms).toLocaleString()
}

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
  clearInterval(updateTimer)
})
</script>

<template>
  <PreflightReview ref="preflightReview" />
  <section class="settings-page animate-fade" :aria-label="$t('Settings')">
    <SettingsSidebar :section="section" />
    <div class="settings-content material-content">
      <header class="settings-header">
        <h2 class="section-title">{{ $t(currentPage.label) }}</h2>
        <p class="section-subtitle">{{ $t(currentPage.description) }}</p>
      </header>
      <div v-if="error || notice" class="settings-feedback">
        <div v-if="error" class="ui-alert ui-alert-error" role="alert">{{ error }}</div>
        <p v-if="notice" class="share-meta" role="status">{{ notice }}</p>
      </div>

    <template v-if="section === 'visuals'">
      <AppearancePreview @select-glass="chooseGlass" />
      <div class="glass-card settings-card">
        <div class="settings-card-head">
          <span class="accent-badge">{{ $t('THEME') }}</span>
          <h3>{{ $t('Color mode') }}</h3>
          <p>{{ $t('Dark, light, or follow the system preference. Saved on your profile for every browser on this appliance.') }}</p>
        </div>
        <div class="theme-picker" role="group" :aria-label="$t('Color theme')">
          <button
            v-for="item in THEME_OPTIONS"
            :key="item[0]"
            type="button"
            class="theme-option"
            :class="{ 'is-active': themePreference === item[0] }"
            :aria-pressed="themePreference === item[0]"
            @click="chooseTheme(item[0])"
          >
            {{ $t(item[1]) }}
          </button>
        </div>
      </div>
      <div class="glass-card settings-card">
        <div class="settings-card-head">
          <span class="accent-badge">{{ $t('LANGUAGE') }}</span>
          <h3>{{ $t('Language') }}</h3>
          <p>{{ $t('Choose French, German, English or Dutch. Saved on your profile for every browser on this appliance.') }}</p>
        </div>
        <LanguageSelect persist />
      </div>
      <div class="glass-card settings-card">
        <div class="settings-card-head">
          <span class="accent-badge">{{ $t('THEMES') }}</span>
          <h3>{{ $t('Themes') }}</h3>
          <p>{{ $t('A wallpaper, day or night, an accent colour and the glass tuning in one go — or make your own: upload an image and set the accent below. Everything can be fine-tuned afterwards.') }}</p>
        </div>
        <div class="theme-gallery" :class="{ 'is-expanded': themesExpanded }" role="group" :aria-label="$t('Themes')">
          <button
            v-for="theme in THEMES"
            :key="theme.id"
            type="button"
            class="theme-card"
            :class="{ 'is-active': activeTheme === theme.id }"
            :aria-pressed="activeTheme === theme.id"
            :disabled="!!themeBusy"
            @click="applyTheme(theme)"
          >
            <span class="theme-card-art" :style="themeArt(theme, 'night')">
              <span class="theme-card-day" :style="themeArt(theme, 'day')"></span>
              <span class="theme-card-dots" aria-hidden="true">
                <span v-for="(dot, idx) in themeDots(theme)" :key="idx" :style="{ background: dot }"></span>
              </span>
            </span>
            <span class="theme-card-name">{{ themeBusy === theme.id ? $t('Applying…') : theme.name }}</span>
          </button>
          <div class="theme-card theme-card-custom" :class="{ 'is-active': wallpaperPreference === 'personal' }">
            <button
              type="button"
              class="theme-card-art"
              :style="customArt"
              :disabled="!!themeBusy || wallpaperBusy"
              :aria-pressed="wallpaperPreference === 'personal'"
              :aria-label="wallpaperImage ? $t('Use your own image') : $t('Upload your own image')"
              @click="wallpaperImage ? chooseWallpaper('personal') : wallpaperFileInput?.click()"
            >
              <span v-if="!wallpaperImage" class="theme-card-empty">{{ wallpaperBusy ? $t('Saving…') : $t('+ Upload an image') }}</span>
              <span v-else class="theme-card-dots" aria-hidden="true">
                <span v-for="(dot, idx) in [form.accent_color, '#121628', '#ffffff', '#f59e0b']" :key="idx" :style="{ background: dot }"></span>
              </span>
            </button>
            <span class="theme-card-name">{{ $t('Your own') }}</span>
            <input
              ref="wallpaperFileInput"
              type="file"
              accept="image/jpeg,image/png,image/webp,image/gif"
              :disabled="wallpaperBusy"
              hidden
              @change="onWallpaperFileChange"
            />
            <span v-if="wallpaperImage" class="theme-card-actions">
              <button type="button" class="ui-btn ui-btn-ghost" :disabled="wallpaperBusy" @click="wallpaperFileInput?.click()">
                {{ wallpaperBusy ? $t('Saving…') : $t('Replace') }}
              </button>
              <button type="button" class="ui-btn ui-btn-ghost" :disabled="wallpaperBusy" @click="removeWallpaperImage">{{ $t('Remove') }}</button>
            </span>
          </div>
        </div>
        <button type="button" class="ui-btn ui-btn-ghost theme-gallery-more" :aria-expanded="themesExpanded" @click="themesExpanded = !themesExpanded">
          {{ themesExpanded ? $t('Show fewer themes') : $t('Show all {count} themes', { count: THEMES.length }) }}
        </button>
      </div>
      <div class="glass-card settings-card">
        <div class="settings-card-head">
          <h3>{{ $t('Display size') }}</h3>
          <p>{{ $t('Adjust text and spacing. Applies immediately and is saved only in this browser.') }}</p>
        </div>
        <div class="theme-picker" role="group" :aria-label="$t('Display size')">
          <button v-for="item in DISPLAY_SIZES" :key="item.value" type="button" class="theme-option"
            :class="{ 'is-active': displaySize === item.value }" :aria-pressed="displaySize === item.value"
            @click="setDisplaySize(item.value)">
            {{ $t(item.label) }} · {{ Math.round(item.scale * 100) }}%
          </button>
        </div>
        <div class="display-size-actions">
          <button type="button" class="ui-btn ui-btn-ghost" :disabled="displaySize === 'standard'" @click="setDisplaySize('standard')">{{ $t('Reset') }}</button>
        </div>
      </div>
      <div class="glass-card settings-card">
        <div class="settings-card-head">
          <span class="accent-badge">{{ $t('GLASS') }}</span>
          <h3>{{ $t('Background and transparency') }}</h3>
          <p>{{ $t('How clear, how soft and how deep the panels feel. Changes show as you drag and are saved on your profile.') }}</p>
        </div>
        <details>
          <summary>{{ $t('Advanced') }}</summary>
          <div class="glass-sliders">
            <label v-for="row in GLASS_SLIDERS" :key="row.key" class="glass-slider">
              <span class="glass-slider-head">
                <span>{{ $t(row.label) }}</span>
                <output class="font-mono">{{ row.fmt(row.get()) }}</output>
              </span>
              <input
                type="range"
                :min="row.min"
                :max="row.max"
                :step="row.step"
                :value="row.get()"
                @input="tuneGlass(row, $event.target.value)"
              />
              <span class="glass-slider-hint">{{ $t(row.hint) }}</span>
            </label>
          </div>
          <div class="wallpaper-personal-actions">
            <button type="button" class="ui-btn ui-btn-ghost" @click="resetGlass">{{ $t('Reset to defaults') }}</button>
          </div>
          <div class="theme-accent">
            <div class="theme-accent-copy">
              <strong>{{ $t('Accent colour') }}</strong>
              <span>{{ $t('Used for links and keyboard focus.') }}</span>
            </div>
            <div class="accent-presets" role="group" :aria-label="$t('Accent presets')">
              <button
                v-for="item in ACCENT_PRESETS"
                :key="item[0]"
                type="button"
                class="accent-preset"
                :class="{ 'is-active': form.accent_color === item[0] }"
                :style="{ '--preset': item[0] }"
                :aria-pressed="form.accent_color === item[0]"
                :title="$t(item[1])"
                :aria-label="$t(item[1])"
                @click="saveAccentColor(item[0])"
              ></button>
            </div>
            <div class="accent-picker">
              <label class="accent-swatch-input" :title="$t('Pick a color')">
                <input v-model="form.accent_color" type="color" @change="saveAccentColor(form.accent_color)" />
              </label>
              <label class="ui-field accent-hex-field">Hex
                <input v-model="form.accent_color" class="ui-input font-mono" maxlength="7" placeholder="#0a6cff" @change="saveAccentColor(form.accent_color)" />
              </label>
              <button type="button" class="ui-btn ui-btn-primary" :disabled="saving" @click="saveAccentColor(form.accent_color)">
                {{ saving ? $t('Saving…') : $t('Save accent') }}
              </button>
              <button v-if="branding.accent_custom" type="button" class="ui-btn ui-btn-ghost" :disabled="saving" @click="resetAccentColor">{{ $t('Reset') }}</button>
            </div>
          </div>
        </details>
      </div>
      <div class="glass-card settings-card">
        <div class="settings-card-head">
          <span class="accent-badge">{{ $t('BRANDING') }}</span>
          <h3>{{ $t('Brand name and icons') }}</h3>
          <p>{{ $t('Rename the header title and replace the header icon, login logo, and favicon. Images are stored on this appliance.') }}</p>
        </div>
        <form class="form-stack" @submit.prevent="saveBrandTitle">
          <label class="ui-field">{{ $t('Header title') }}
            <input
              v-model="form.brand_title"
              class="ui-input"
              maxlength="64"
              required
              placeholder="AIO Media Server Manager"
            />
          </label>
          <div class="ui-switch-row">
            <div class="ui-switch-copy">
              <strong id="header-logo-only-label">{{ $t('Show only the header logo') }}</strong>
              <span id="header-logo-only-help">{{ $t('Uses the image uploaded under Logo.') }}</span>
            </div>
            <button type="button" class="ui-switch" role="switch" aria-labelledby="header-logo-only-label" aria-describedby="header-logo-only-help"
              :aria-checked="form.header_logo_only" @click="form.header_logo_only = !form.header_logo_only">
              <span class="ui-switch-thumb"></span>
            </button>
          </div>
          <button type="submit" class="ui-btn ui-btn-primary" :disabled="saving">
            {{ saving ? $t('Saving…') : $t('Save header') }}
          </button>
        </form>
        <div class="brand-asset-list">
          <div
            v-for="(slot, key) in branding.slots"
            :key="key"
            class="brand-asset-row brand-style-asset"
          >
            <h4 class="brand-style-title">{{ $t(slot.label) }}</h4>
            <img :src="slot.url" :alt="$t(slot.label)" class="brand-asset-preview" :class="{ 'is-logo': key === 'logo' }" />
            <div class="brand-asset-copy">
              <span>{{ $t(slot.help) }}</span>
              <span class="brand-asset-size">{{ $t('Required / recommended:') }} {{ $t(slot.recommended) }}</span>
              <span class="share-idle">{{ slot.custom ? $t("Custom image in use.") : $t("Built-in placeholder — upload to replace.") }}</span>
            </div>
            <div class="brand-asset-actions">
              <label class="ui-btn ui-btn-ghost brand-upload-btn">
                {{ brandUploading === key ? $t("Uploading…") : $t('Upload') }}
                <input
                  type="file"
                  accept="image/png,image/jpeg,image/webp,image/gif,image/x-icon,.ico"
                  :disabled="brandUploading === key"
                  @change="uploadBrandSlot(key, $event)"
                />
              </label>
              <button
                v-if="slot.custom"
                type="button"
                class="ui-btn ui-btn-ghost"
                :disabled="brandUploading === key"
                @click="resetBrandSlot(key)"
              >
                {{ $t('Reset') }}
              </button>
            </div>
          </div>
          <p v-if="!Object.keys(branding.slots || {}).length" class="share-idle">
            {{ $t('Loading branding options…') }}
          </p>
        </div>
      </div>
    </template>

    <template v-else-if="section === 'account'">
      <div class="glass-card settings-card settings-profile-card">
        <div class="settings-card-head">
          <span class="accent-badge">{{ $t('ACCOUNT') }}</span>
          <h3>{{ $t('Profile') }}</h3>
          <p>{{ $t('Update your personal details.') }}</p>
        </div>
        <div class="brand-asset-list account-avatar-block">
          <div class="brand-asset-row">
            <div class="account-avatar-preview" :class="{ 'has-image': profileAvatar.has_avatar && profileAvatar.avatar_url }" aria-hidden="true">
              <img
                v-if="profileAvatar.has_avatar && profileAvatar.avatar_url"
                :src="profileAvatar.avatar_url"
                alt=""
              />
              <span v-else>{{ (form.username || 'A').charAt(0).toUpperCase() }}</span>
            </div>
            <div class="brand-asset-copy">
              <strong>{{ $t('Profile image') }}</strong>
              <span>{{ $t('Use a square PNG, JPEG or WebP image, at least 128 × 128 px.') }}</span>
              <span class="brand-asset-size">{{ $t('Recommended: 512 × 512 px') }}</span>
              <span class="share-idle">
                {{ profileAvatar.has_avatar ? $t('Custom image in use.') : $t('Using your username initial.') }}
              </span>
            </div>
            <div class="brand-asset-actions">
              <label class="ui-btn ui-btn-ghost brand-upload-btn">
                {{ avatarUploading ? $t("Uploading…") : $t('Upload') }}
                <input
                  type="file"
                  accept="image/png,image/jpeg,image/webp,image/gif"
                  :disabled="avatarUploading"
                  @change="uploadProfileAvatar($event)"
                />
              </label>
              <button
                v-if="profileAvatar.has_avatar"
                type="button"
                class="ui-btn ui-btn-ghost"
                :disabled="avatarUploading"
                @click="resetProfileAvatar"
              >
                {{ $t('Remove') }}
              </button>
            </div>
          </div>
        </div>
        <form class="form-stack profile-form" @submit.prevent="saveAccount">
          <label class="ui-field">{{ $t('Username') }}
            <input v-model="form.username" class="ui-input" required />
          </label>
          <label class="ui-field">{{ $t('First name') }}
            <input v-model="form.first_name" class="ui-input" maxlength="80" autocomplete="given-name" />
          </label>
          <label class="ui-field">{{ $t('Last name') }}
            <input v-model="form.last_name" class="ui-input" maxlength="80" autocomplete="family-name" />
          </label>
          <label class="ui-field">{{ $t('Email') }}
            <input v-model="form.email" type="email" class="ui-input" required />
          </label>
          <button type="submit" class="ui-btn ui-btn-primary" :disabled="saving">{{ saving ? $t('Saving…') : $t('Save profile') }}</button>
        </form>
      </div>
      <div class="glass-card settings-card">
        <div class="settings-card-head">
          <h3>{{ $t('Change password') }}</h3>
          <p>{{ $t('Enter your current password and choose a new password.') }}</p>
        </div>
        <form class="form-stack profile-form" @submit.prevent="savePassword">
          <label class="ui-field">{{ $t('Current password') }}
            <input v-model="passwordForm.current_password" type="password" class="ui-input" required autocomplete="current-password" />
          </label>
          <label class="ui-field">{{ $t('New password') }}
            <input v-model="passwordForm.new_password" type="password" class="ui-input" required minlength="8" autocomplete="new-password" />
          </label>
          <label class="ui-field">{{ $t('Confirm new password') }}
            <input v-model="passwordForm.confirm_password" type="password" class="ui-input" required minlength="8" autocomplete="new-password" />
          </label>
          <button type="submit" class="ui-btn ui-btn-primary" :disabled="passwordSaving">{{ passwordSaving ? $t('Saving…') : $t('Change password') }}</button>
        </form>
      </div>
      <StreamingSettings scope="admin" />
      <TwoFactorSettings @changed="passkeyRevision++" />
      <PasskeySettings :key="passkeyRevision" />
    </template>

    <template v-else-if="section === 'system'">
      <div class="glass-card settings-card">
        <div class="settings-card-head">
          <h3>{{ $t('Time and logging') }}</h3>
          <p>{{ $t('Timezone for backups, updates, and logs. Log level applies immediately.') }}</p>
        </div>
        <form class="form-stack" @submit.prevent="patchSettings({ timezone: form.timezone, log_level: form.log_level })">
          <label class="ui-field">{{ $t('Timezone') }}
            <UiSelect
              v-model="form.timezone"
              searchable
              :search-placeholder="$t('Search')"
              :empty-label="$t('No matches')"
              :aria-label="$t('Timezone')"
              :options="timezoneOptions"
            />
          </label>
          <label class="ui-field">{{ $t('Log level') }}
            <UiSelect
              v-model="form.log_level"
              :options="LOG_LEVELS.map(level => ({ value: level.value, label: $t(level.label) }))"
            />
          </label>
          <button type="submit" class="ui-btn ui-btn-primary" :disabled="saving">{{ $t('Save') }}</button>
        </form>
        <p class="share-idle">{{ $t('Manager listen address') }} {{ snapshot.api_host }}:{{ snapshot.api_port }} {{ $t('is compose/env only.') }}</p>
      </div>
      <div class="glass-card settings-card">
        <div class="settings-card-head">
          <h3>{{ $t('File permissions') }}</h3>
          <p>{{ $t('Saving PUID/PGID restarts running apps so new files stay owned correctly.') }}</p>
        </div>
        <form class="form-stack" @submit.prevent="patchSettings({ puid: Number(form.puid), pgid: Number(form.pgid) })">
          <label class="ui-field">PUID
            <input v-model.number="form.puid" type="number" min="1" class="ui-input font-mono" required />
          </label>
          <label class="ui-field">PGID
            <input v-model.number="form.pgid" type="number" min="1" class="ui-input font-mono" required />
          </label>
          <button type="submit" class="ui-btn ui-btn-primary" :disabled="saving">{{ $t('Save and restart apps') }}</button>
        </form>
      </div>
      <div class="glass-card settings-card">
        <div class="settings-card-head">
          <span class="accent-badge">{{ $t('HOST') }}</span>
          <h3>{{ $t('System info') }}</h3>
          <p>{{ $t('Read-only. Changing bind mounts is a host/compose job; this UI does not remount disks.') }}</p>
        </div>
        <dl class="info-grid">
          <div>
            <dt>{{ $t('Version') }}</dt>
            <dd class="font-mono" :title="buildSha ? $t('Build {sha}', { sha: buildSha }) : undefined">{{ versionText || '—' }}</dd>
          </div>
          <div>
            <dt>{{ $t('Architecture') }}</dt>
            <dd class="font-mono">{{ archName(hostArch) }}</dd>
          </div>
          <div>
            <dt>{{ $t('CPU') }}</dt>
            <dd class="font-mono">
              {{ metrics.cpu_count || '—' }} {{ $t('cores ·') }} {{ metrics.cpu_percent != null ? Math.round(metrics.cpu_percent) + '%' : '—' }}
            </dd>
          </div>
          <div>
            <dt>{{ $t('Memory') }}</dt>
            <dd class="font-mono">
              {{ formatBytes((metrics.memory?.total || 0) - (metrics.memory?.available || 0)) }}
              / {{ formatBytes(metrics.memory?.total) }}
            </dd>
          </div>
          <div>
            <dt :title="$t('The disk holding the manager itself. Your config, downloads and media are listed under Storage paths.')">{{ $t('System disk') }}</dt>
            <dd class="font-mono">
              <template v-if="metrics.disk?.total">
                {{ formatBytes(metrics.disk.used) }} {{ $t('used ·') }} {{ formatBytes(diskRemaining) }} {{ $t('free /') }} {{ formatBytes(metrics.disk.total) }}
                <span v-if="metrics.disk.percent != null"> ({{ metrics.disk.percent < 1 ? '<1' : Math.round(metrics.disk.percent) }}%)</span>
              </template>
              <template v-else>—</template>
            </dd>
          </div>
          <div>
            <dt>{{ $t('Hardlinks') }}</dt>
            <dd>{{ hardlinks == null ? '—' : hardlinks ? $t("Supported between downloads and media") : $t("Not available — *Arr will copy") }}</dd>
          </div>
          <div>
            <dt>{{ $t('Transcoding') }}</dt>
            <dd>{{ transcoding.available ? $t("Hardware GPU available") : $t("Software only") }}</dd>
          </div>
        </dl>
      </div>
      <div class="glass-card settings-card">
        <div class="settings-card-head">
          <h3>{{ $t('Storage paths') }}</h3>
          <p>{{ $t('Filesystem format and capacity for config, downloads, and media. Edit mounts in docker-compose, not here.') }}</p>
        </div>
        <div class="storage-table-wrap">
          <table class="storage-table">
            <thead>
              <tr><th>{{ $t('Path') }}</th><th>{{ $t('Format') }}</th><th>{{ $t('Capacity') }}</th></tr>
            </thead>
            <tbody>
              <tr v-for="row in storageRows" :key="row.label">
                <td>
                  <strong>{{ prettyLabel(row.label) }}</strong>
                  <span class="path-line font-mono">{{ row.path }}</span>
                </td>
                <td class="font-mono">{{ row.fs_type || '—' }}</td>
                <td class="font-mono">
                  {{ formatBytes(row.disk_used) }} / {{ formatBytes(row.disk_total) }}
                </td>
              </tr>
              <tr v-if="!storageRows.length">
                <td colspan="3" class="share-idle">{{ $t('Storage details unavailable. Check that config, downloads, and media mounts are readable, then reload Settings.') }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </template>

    <template v-else-if="section === 'updates'">
      <div class="glass-card settings-card">
        <div class="settings-card-head">
          <h3>{{ $t('Updates') }}</h3>
          <p>{{ $t('Check GitHub in the host timezone (System). Apply can stay off (header notice only) or match the check schedule. Catalog apps can be applied in-place. A newer appliance image is notified only — pull and recreate on the host.') }}</p>
        </div>
        <p class="share-meta" v-if="snapshot.updates">
          {{ $t('Last check') }} {{ formatWhen(snapshot.updates.last_check_at) }}
          {{ $t('· last apply') }} {{ formatWhen(snapshot.updates.last_apply_at) }}
          · {{ (snapshot.updates.available || []).length }} {{ $t('waiting') }}
          <span v-if="snapshot.updates.paused"> {{ $t('· paused (') }}{{ snapshot.updates.paused_reason }})</span>
        </p>
        <p class="share-meta" v-if="snapshot.updates?.appliance">
          {{ $t('Appliance') }} {{ snapshot.updates.appliance.installed_version }}
          <span v-if="!snapshot.updates.appliance.running_sha"> {{ $t('· local build (no image SHA)') }}</span>
        </p>
        <form class="form-stack" @submit.prevent="patchSettings({
          update_check_schedule: form.update_check_schedule,
          update_apply_schedule: form.update_apply_schedule,
          update_time: form.update_time,
          update_weekday: Number(form.update_weekday),
          update_day_of_month: Number(form.update_day_of_month)
        })">
          <label class="ui-field">{{ $t('Check schedule') }}
            <UiSelect
              v-model="form.update_check_schedule"
              :options="[
                { value: 'off', label: $t('Off') },
                { value: 'daily', label: $t('Daily') },
                { value: 'weekly', label: $t('Weekly') },
                { value: 'monthly', label: $t('Monthly') },
              ]"
            />
          </label>
          <label class="ui-field">{{ $t('Apply schedule') }}
            <UiSelect
              v-model="form.update_apply_schedule"
              :options="[
                { value: 'off', label: $t('Off (notify only)') },
                { value: 'same', label: $t('Same as check') },
                { value: 'daily', label: $t('Daily') },
                { value: 'weekly', label: $t('Weekly') },
                { value: 'monthly', label: $t('Monthly') },
              ]"
            />
          </label>
          <label class="ui-field">{{ $t('Time of day') }}
            <input v-model="form.update_time" type="time" class="ui-input font-mono" />
          </label>
          <label v-if="form.update_check_schedule === 'weekly' || form.update_apply_schedule === 'weekly'" class="ui-field">{{ $t('Weekday') }}
            <UiSelect
              v-model="form.update_weekday"
              :options="[
                { value: 0, label: $t('Monday') },
                { value: 1, label: $t('Tuesday') },
                { value: 2, label: $t('Wednesday') },
                { value: 3, label: $t('Thursday') },
                { value: 4, label: $t('Friday') },
                { value: 5, label: $t('Saturday') },
                { value: 6, label: $t('Sunday') },
              ]"
            />
          </label>
          <label v-if="form.update_check_schedule === 'monthly' || form.update_apply_schedule === 'monthly'" class="ui-field">{{ $t('Day of month') }}
            <input v-model.number="form.update_day_of_month" type="number" min="1" max="28" class="ui-input font-mono" />
          </label>
          <div class="share-row">
            <button type="submit" class="ui-btn ui-btn-primary" :disabled="saving">{{ $t('Save schedule') }}</button>
            <button type="button" class="ui-btn ui-btn-ghost" :disabled="saving" @click="runUpdateCheck">{{ $t('Check now') }}</button>
          </div>
        </form>
        <div v-if="catalogUpdates.length > 1" class="share-row update-all-row">
          <button type="button" class="ui-btn ui-btn-primary" :disabled="!!updatingApp || !!updateAllProgress || saving" @click="updateAllApps">
            {{ $t('Update all (') }}{{ catalogUpdates.length }})
          </button>
          <span v-if="updateAllProgress" class="share-meta" role="status">{{ updateAllProgress }}</span>
        </div>
        <ul v-if="(snapshot.updates?.available || []).length" class="backup-list">
          <li v-for="item in snapshot.updates.available" :key="item.name">
            <div>
              <strong>{{ item.display_name || item.name }}</strong>
              <span class="path-line font-mono">{{ item.installed_version || '—' }} → {{ item.latest_version }}</span>
              <span v-if="item.kind === 'appliance'" class="path-line">{{ item.apply_hint }}</span>
              <span v-if="updatingApp === item.name && updateStep" class="path-line" role="status">
                {{ updateStep }}<template v-if="updateElapsed"> · {{ updateElapsed }}</template>
              </span>
            </div>
            <div v-if="item.kind !== 'appliance'" class="share-row">
              <a class="ui-btn ui-btn-ghost" :href="`#/catalog?q=${encodeURIComponent(item.name)}`">{{ $t('Open in Catalog') }}</a>
              <button type="button" class="ui-btn ui-btn-primary" :disabled="!!updatingApp || !!updateAllProgress" @click="updateOneApp(item)">
                {{ updatingApp === item.name ? $t("Updating…") : $t("Update") }}
              </button>
            </div>
          </li>
        </ul>
      </div>
      <div class="glass-card settings-card">
        <div class="settings-card-head">
          <h3>{{ $t('GitHub token') }}</h3>
          <p>{{ $t('Optional. Catalog installs and scheduled update checks stay under the authenticated rate limit.') }}</p>
        </div>
        <p class="share-meta">{{ githubConfigured ? $t("A token is saved.") : $t("No token configured.") }}</p>
        <form class="form-stack" @submit.prevent="patchSettings({ github_token: form.github_token })">
          <label class="ui-field">{{ $t('Personal access token (blank clears it)') }}
            <input v-model="form.github_token" type="password" class="ui-input font-mono" autocomplete="off" />
          </label>
          <button type="submit" class="ui-btn ui-btn-primary" :disabled="saving">{{ $t('Save token') }}</button>
        </form>
      </div>
    </template>

    <BackupSettings v-else-if="section === 'backups'" :controller="backupController" :form="form" :snapshot="snapshot" :saving="saving" :format-bytes="formatBytes" :format-when="formatWhen" @save="patchSettings" />

    <template v-else-if="section === 'vpn'">
      <div class="glass-card settings-card">
        <div class="settings-card-head">
          <h3>{{ $t('VPN') }}</h3>
          <p>{{ $t('qBittorrent, Prowlarr, Flaresolverr, and Shelfmark. Usenet always bypasses the tunnel.') }}</p>
        </div>
        <p class="share-meta">{{ vpnLive.enabled ? $t("VPN is on") : $t("VPN is off") }}{{ vpnLive.provider ? ` · ${vpnLive.provider}` : '' }}{{ vpnLive.protocol ? ` · ${vpnLive.protocol}` : '' }}</p>
        <div class="setting-status">
          <span class="setting-chip" :class="vpnLive.enabled ? 'is-on' : 'is-off'">{{ vpnLive.enabled ? $t("Enabled") : $t('Off') }}</span>
          <span class="setting-chip" :class="vpnLive.config_present ? 'is-on' : 'is-warn'">{{ vpnLive.config_present ? $t("Config saved") : $t("No config") }}</span>
          <span class="setting-chip" :class="vpnLive.tunnel_up ? 'is-on' : (vpnLive.enabled ? 'is-bad' : 'is-off')">{{ vpnLive.tunnel_up ? $t("Tunnel up") : $t('Tunnel down') }}</span>
        </div>
        <p v-if="vpnLive.config_present" class="share-meta font-mono">{{ vpnLive.config_path }}</p>
        <div class="share-row" style="margin: 0.75rem 0 1rem;">
          <button
            type="button"
            class="ui-btn ui-btn-primary"
            :disabled="saving || vpnBusy || !vpnLive.config_present || !!vpnLive.tunnel_up"
            @click="controlVpn('start')"
          >{{ vpnBusy ? $t("Working…") : $t('Start') }}</button>
          <button
            type="button"
            class="ui-btn ui-btn-ghost"
            :disabled="saving || vpnBusy || (!vpnLive.tunnel_up && !vpnLive.enabled)"
            @click="controlVpn('stop')"
          >{{ $t('Stop') }}</button>
          <button
            type="button"
            class="ui-btn ui-btn-ghost"
            :disabled="saving || vpnBusy || !vpnLive.config_present"
            @click="controlVpn('restart')"
          >{{ $t('Restart') }}</button>
        </div>
        <form class="form-stack" @submit.prevent="saveVpn">
          <div class="ui-switch-row">
            <div class="ui-switch-copy">
              <strong>{{ $t('Enable VPN') }}</strong>
              <span>{{ $t('On: kill switch — qBittorrent, Prowlarr, Flaresolverr, and Shelfmark only run when the tunnel is up. Off: those apps can start on the house network. Use Start / Stop / Restart for the tunnel.') }}</span>
            </div>
            <button
              type="button"
              class="ui-switch"
              role="switch"
              :aria-checked="form.vpn_enabled ? 'true' : 'false'"
              :disabled="saving || vpnBusy"
              @click="toggleVpn"
            >
              <span class="ui-switch-thumb"></span>
            </button>
          </div>
          <label class="ui-field">{{ $t('Provider') }}
            <UiSelect
              v-model="form.vpn_provider"
              :options="(vpnLive.supported_providers || ['privadovpn', 'custom']).map((p) => ({ value: p, label: p }))"
            />
          </label>
          <VpnConfigFields
            v-model:protocol="form.vpn_protocol"
            v-model:path="form.vpn_config_path"
            v-model:text="form.vpn_config_text"
            :has-config="!!vpnLive.config_present"
          />
          <button type="submit" class="ui-btn ui-btn-primary" :disabled="saving">{{ $t('Save VPN') }}</button>
        </form>
      </div>
    </template>
    <template v-else-if="section === 'remote'">
      <div class="glass-card settings-card">
        <div class="settings-card-head">
          <h3>Cloudflare Tunnel</h3>
          <p>
            {{ $t('In Cloudflare: Networking → Tunnels → create a Cloudflared tunnel → copy only the') }}
            <code>eyJ…</code> {{ $t('token from the install command (do not run that command on this NAS). Paste it below, enable the tunnel, and Save. Token is stored on disk and never shown again. Full walkthrough: project file') }} <code>deploy/CLOUDFLARE.md</code>.
          </p>
        </div>
        <div class="setting-status" aria-live="polite">
          <span class="setting-chip" :class="tunnelLive.enabled ? 'is-on' : 'is-off'">
            {{ tunnelLive.enabled ? $t("Enabled") : $t('Off') }}
          </span>
          <span
            class="setting-chip"
            :class="(tunnelLive.token_saved || tunnelLive.token_present) ? 'is-on' : (tunnelLive.enabled ? 'is-bad' : 'is-warn')"
          >
            {{ (tunnelLive.token_saved || tunnelLive.token_present) ? $t("Token saved") : $t("No token") }}
          </span>
          <span
            class="setting-chip"
            :class="tunnelLive.connected ? 'is-on' : (tunnelLive.enabled ? (tunnelLive.running ? 'is-warn' : 'is-bad') : 'is-off')"
          >
            {{ tunnelLive.connected ? $t("Tunnel up") : (tunnelLive.running ? $t("Connecting…") : $t('Tunnel down')) }}
          </span>
          <span class="setting-chip" :class="tunnelLive.binary_present ? 'is-on' : 'is-bad'">
            {{ tunnelLive.binary_present ? $t("cloudflared ready") : $t("cloudflared missing") }}
          </span>
        </div>
        <p class="ui-alert ui-alert-warning">
          {{ $t('Run a tunnel token on one server only. If another server (say, the one this replaces) still runs it, Cloudflare splits visitors between both and every login ends in "Session expired". Give a new server its own tunnel.') }}
        </p>
        <p class="share-meta">{{ tunnelLive.summary || $t('Connection status will appear here.') }}</p>
        <p v-if="tunnelLive.token_saved || tunnelLive.token_present" class="share-meta font-mono">
          {{ $t('Stored at') }} {{ tunnelLive.token_file || '/config/cloudflare/tunnel.token' }}
        </p>
        <form class="form-stack" @submit.prevent="saveCloudflare">
          <div class="ui-switch-row">
            <div class="ui-switch-copy">
              <strong>{{ $t('Enable tunnel') }}</strong>
              <span>{{ $t('Requires cloudflared in the image and a tunnel token.') }}</span>
            </div>
            <button type="button" class="ui-switch" role="switch" :aria-checked="form.cloudflare_tunnel_enabled ? 'true' : 'false'" @click="form.cloudflare_tunnel_enabled = !form.cloudflare_tunnel_enabled">
              <span class="ui-switch-thumb"></span>
            </button>
          </div>
          <label class="ui-field">
            {{ $t('Tunnel token') }}
            <span class="ui-field-hint">
              {{ (tunnelLive.token_saved || tunnelLive.token_present)
                ? $t('A token is already saved. Leave blank to keep it, or paste a new eyJ… token to replace it.')
                : $t('Paste the eyJ… connector token from Cloudflare (base64 credentials, not your API token). Stored on disk and never shown again.') }}
            </span>
            <input
              v-model="form.cloudflare_tunnel_token"
              type="password"
              class="ui-input font-mono"
              autocomplete="off"
              :placeholder="(tunnelLive.token_saved || tunnelLive.token_present) ? $t('•••• token saved — paste to replace') : 'eyJ…'"
            />
          </label>
          <label class="ui-field">{{ $t('Trusted reverse-proxy IPs') }}
            <span class="ui-field-hint">
              {{ $t('Leave empty for LAN-only or Cloudflare Tunnel (tunnel auto-trusts 127.0.0.1). Only list IPs/CIDRs of a reverse proxy you run in front of this app (nginx, Caddy, …). Comma-separated. Do not use Cloudflare edge IPs here.') }}
            </span>
            <input v-model="form.trusted_proxies" class="ui-input font-mono" placeholder="172.17.0.1,10.0.0.0/8" />
          </label>
          <label class="ui-field">{{ $t('Public app domain (Open UI over tunnel)') }}
            <span class="ui-field-hint">
              {{ $t('DNS zone for Catalog Open UI when you use HTTPS / Cloudflare, e.g.') }} <code>example.com</code>
              {{ $t('or') }} <code>example.co.uk</code>
              {{ $t('→ links become') }} <code>https://sonarr.example.com</code>{{ $t('. Leave empty to derive from the current host (') }}<code>media.example.com</code> → <code>example.com</code>,
              <code>media.example.co.uk</code> → <code>example.co.uk</code>{{ $t('). LAN IP access still uses') }} <code>http://nas-ip:port</code>.
            </span>
            <input
              v-model="form.public_app_base_domain"
              class="ui-input font-mono"
              placeholder="example.com"
              autocomplete="off"
            />
          </label>
          <button type="submit" class="ui-btn ui-btn-primary" :disabled="saving">{{ $t('Save') }}</button>
        </form>
      </div>
      <div class="glass-card settings-card">
        <div class="settings-card-head">
          <h3>{{ $t('Public subdomains') }}</h3>
          <p>
            {{ $t('Choose a subdomain per app for Catalog') }} <strong>{{ $t('Open UI') }}</strong> {{ $t('and Home widget links (for example') }} <code>tv</code> → <code>https://tv.example.com</code>{{ $t('). With a Cloudflare API token,') }} <strong>{{ $t('Publish to Cloudflare') }}</strong> {{ $t('creates the published application (hostname →') }} <code>http://127.0.0.1:port</code>{{ $t(') and DNS CNAME for you.') }}
          </p>
        </div>
        <div class="setting-status" aria-live="polite">
          <span class="setting-chip" :class="apiTokenConfigured ? 'is-on' : 'is-warn'">
            {{ apiTokenConfigured ? $t("API token saved") : $t("API token needed to publish") }}
          </span>
          <span class="setting-chip" :class="publicTunnelChip.cls">
            {{ $t(publicTunnelChip.label) }}
          </span>
        </div>
        <p v-if="hostnameMeta.tunnel_decode_error" class="share-meta">{{ hostnameMeta.tunnel_decode_error }}</p>
        <p v-else-if="publicTunnelChip.label === 'Cloudflare tunnel needed'" class="share-meta">
          {{ $t('Enable') }} <strong>Cloudflare Tunnel</strong> {{ $t('above and paste the') }} <code>eyJ…</code> {{ $t('connector token (not the API token). Publish needs a running tunnel plus an API token.') }}
        </p>
        <form class="form-stack" @submit.prevent="saveHostnames">
          <label class="ui-field">
            {{ $t('Cloudflare API token') }}
            <span class="ui-field-hint">
              {{ $t('Publish to Cloudflare uses a separate API token. Keep the tunnel connector token in the tunnel settings.') }}
              <a
                href="https://developers.cloudflare.com/fundamentals/api/get-started/create-token/"
                target="_blank"
                rel="noopener noreferrer"
              >{{ $t('Cloudflare token setup') }}</a>
              <br />
              {{ $t('Open My Profile → API Tokens or Manage Account → API Tokens. Select Create Token and start from scratch.') }}
              <br />
              {{ $t('For your Cloudflare account, add Cloudflare One Connector: cloudflared → Edit.') }}
              <br />
              {{ $t('For the domain you publish, add DNS → Edit and Zone → Read under the Zone policy.') }}
              <br />
              {{ $t('Select Continue to summary, then Create Token. Paste the new token here to replace a saved token, or leave this field blank to keep it.') }}
            </span>
            <input
              v-model="form.cloudflare_api_token"
              type="password"
              class="ui-input font-mono"
              autocomplete="new-password"
              data-1p-ignore
              data-lpignore="true"
              :placeholder="apiTokenConfigured ? $t('•••• token saved — paste to replace') : $t('Cloudflare API token')"
            />
          </label>
          <div class="hostname-table-wrap">
            <table class="storage-table hostname-table">
              <thead>
                <tr>
                  <th>{{ $t('Expose') }}</th>
                  <th>{{ $t('App') }}</th>
                  <th>{{ $t('Subdomain') }}</th>
                  <th>{{ $t('Public URL') }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in hostnameRoutes" :key="row.name">
                  <td>
                    <button
                      type="button"
                      class="ui-switch"
                      role="switch"
                      :aria-checked="row.enabled ? 'true' : 'false'"
                      :aria-label="$t('Expose {name}', { name: row.display_name })"
                      @click="row.enabled = !row.enabled"
                    >
                      <span class="ui-switch-thumb"></span>
                    </button>
                  </td>
                  <td>
                    <strong>{{ row.display_name }}</strong>
                    <span class="path-line">{{ row.name }} {{ $t('· port') }} {{ row.port }}{{ row.installed ? '' : $t(' · not installed') }}{{ row.access_gate ? ' · ' + $t('Cloudflare Access') : ' · ' + $t('Own login') }}</span>
                  </td>
                  <td>
                    <input
                      v-model="row.subdomain"
                      class="ui-input font-mono"
                      :placeholder="row.default_subdomain"
                      autocomplete="off"
                    />
                  </td>
                  <td class="font-mono hostname-preview">{{ previewHostnameUrl(row) }}</td>
                </tr>
                <tr v-if="!hostnameRoutes.length">
                  <td colspan="4" class="share-idle">{{ $t('No apps listed yet — reload Settings or check Catalog.') }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <div class="share-row">
            <button type="submit" class="ui-btn ui-btn-primary" :disabled="saving || hostnameBusy">
              {{ $t('Save subdomains') }}
            </button>
            <button
              type="button"
              class="ui-btn ui-btn-primary"
              :disabled="saving || hostnameBusy || (!apiTokenConfigured && !form.cloudflare_api_token)"
              @click="publishHostnames"
            >
              {{ $t('Publish to Cloudflare') }}
            </button>
            <button
              v-if="apiTokenConfigured"
              type="button"
              class="ui-btn ui-btn-ghost"
              :disabled="saving || hostnameBusy"
              @click="clearCloudflareApiToken"
            >
              {{ $t('Clear API token') }}
            </button>
          </div>
          <label class="ui-field">
            {{ $t('Cloudflare Access emails') }}
            <span class="ui-field-hint">
              {{ $t('Add Cloudflare Access puts a login gate on the exposed *Arr apps, download clients, Seerr, and NeutArr, using a login method you already created in Zero Trust. Jellyfin, Plex, and this dashboard keep their own login. List the email addresses that may enter, separated by commas or new lines. Leave this empty only when the only login method is Cloudflare with Restrict to account members.') }}
              <span v-if="accessIdps.length">
                {{ $t('Login methods found:') }}
                {{ accessIdps.map((row) => row.name || row.type).join(', ') }}.
              </span>
              <span v-else-if="accessIdpError">{{ accessIdpError }}</span>
            </span>
            <textarea
              v-model="accessEmails"
              class="ui-input font-mono"
              rows="3"
              autocomplete="off"
              placeholder="name@example.com"
            ></textarea>
          </label>
          <div class="share-row">
            <button
              type="button"
              class="ui-btn ui-btn-primary"
              :disabled="saving || hostnameBusy || (!apiTokenConfigured && !form.cloudflare_api_token)"
              @click="addCloudflareAccess"
            >
              {{ $t('Add Cloudflare Access') }}
            </button>
          </div>
          <p class="share-meta">
            {{ $t('The API token also needs Access: Apps and Policies Write, and Access: Organizations, Identity Providers, and Groups Read. Publish the tunnel before adding Access. AIO does not create the login method itself.') }}
          </p>
          <p class="share-meta">
            <strong>{{ $t('Save') }}</strong> {{ $t('updates Catalog Open UI and Home widget links in AIO.') }}
            <strong>{{ $t('Publish to Cloudflare') }}</strong> {{ $t('writes enabled hostnames into your tunnel (published applications) and creates proxied DNS CNAMEs under the public app domain. Changing an exposed app’s listen port updates the tunnel service when an API token is saved. Disabling an app and publishing removes its ingress hostname; the DNS CNAME may remain (tunnel 404). LAN browsing still uses') }} <code>http://nas-ip:port</code>{{ $t('. For zones like') }} <code>example.co.uk</code>{{ $t(', set Public app domain to that full zone. Secure public hostnames with') }} <code>deploy/CLOUDFLARE_ACCESS.md</code>.
          </p>
        </form>
      </div>
    </template>

    <SupportSettings v-else-if="section === 'support'" administrator />

    <MediaUsersSettings v-else-if="section === 'users'" />

    <NotificationSettings v-else-if="section === 'notifications'" />

    <template v-else-if="section === 'usenet'">
      <div class="glass-card settings-card">
        <div class="settings-card-head">
          <h3>{{ $t('Usenet provider') }}</h3>
          <p>{{ $t('The news server from your Usenet provider. Saving sends it to SABnzbd and NZBGet. Usenet downloads never use the VPN.') }}</p>
        </div>
        <div class="setting-status">
          <span class="setting-chip" :class="usenet.server ? 'is-on' : 'is-off'">{{ usenet.server ? $t("Server saved") : $t("No server yet") }}</span>
          <span v-for="name in usenetClientNames" :key="name" class="setting-chip is-on">{{ $t('Sends to') }} {{ name }}</span>
          <span v-if="!usenetClientNames.length" class="setting-chip is-warn">{{ $t('No SABnzbd or NZBGet installed') }}</span>
        </div>
        <form class="form-stack" @submit.prevent="saveUsenet">
          <label class="ui-field">{{ $t('Server') }}
            <input v-model.trim="usenetForm.host" class="ui-input font-mono" placeholder="news.example.com" autocomplete="off" required />
          </label>
          <div class="usenet-pair">
            <label class="ui-field">{{ $t('Port') }}
              <input v-model.number="usenetForm.port" class="ui-input font-mono" type="number" min="1" max="65535" />
            </label>
            <label class="ui-field">{{ $t('Connections') }}
              <input v-model.number="usenetForm.connections" class="ui-input font-mono" type="number" min="1" max="100" />
            </label>
          </div>
          <div class="usenet-pair">
            <label class="ui-field">{{ $t('Username') }}
              <input v-model.trim="usenetForm.username" class="ui-input font-mono" autocomplete="off" />
            </label>
            <label class="ui-field">{{ $t('Password') }}
              <input
                v-model="usenetForm.password"
                class="ui-input"
                type="password"
                autocomplete="new-password"
                :placeholder="usenet.server?.has_password ? $t('Saved — leave blank to keep') : ''"
              />
            </label>
          </div>
          <div class="ui-switch-row">
            <div class="ui-switch-copy">
              <strong>SSL / TLS</strong>
              <span>{{ $t('Encrypt the connection to the news server. Most providers use port 563 with SSL.') }}</span>
            </div>
            <button
              type="button"
              class="ui-switch"
              role="switch"
              :aria-checked="usenetForm.ssl ? 'true' : 'false'"
              @click="usenetForm.ssl = !usenetForm.ssl"
            >
              <span class="ui-switch-thumb"></span>
            </button>
          </div>
          <button type="submit" class="ui-btn ui-btn-primary" :disabled="saving || !usenetForm.host">
            {{ saving ? $t('Saving…') : $t('Save Usenet server') }}
          </button>
          <p class="settings-hint">
            {{ $t("NZB indexers such as NZBgeek or Usenet Crawler are added in Prowlarr → Indexers, as Generic Newznab with the site's API key. Prowlarr shares them with Sonarr and Radarr.") }}
          </p>
        </form>
      </div>
    </template>
    <template v-else-if="section === 'homepage'">
      <div class="glass-card settings-card">
        <div class="settings-card-head">
          <h3>{{ $t('Sign-in welcome message') }}</h3>
          <p>{{ $t('Shown on the sign-in screen under the logo. Leave it empty to hide the line.') }}</p>
        </div>
        <form class="form-stack" @submit.prevent="saveLoginMessage">
          <label class="ui-field">{{ $t('Personal message') }}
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
          <p>{{ $t('The row of app icons at the bottom of Home. Arrange the rest of Home with the layout button in the page tabs.') }}</p>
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
      <TvConnections />
      <HomeyConnections />
      <div class="glass-card settings-card">
        <div class="settings-card-head">
          <h3>{{ $t('Jellyfin API key') }}</h3>
          <p>
            {{ $t('Home → Recently added uses this key. Create one in Jellyfin Dashboard → API Keys (or paste the access token). Paste a new key to replace it.') }}
          </p>
        </div>
        <div class="setting-status">
          <span class="setting-chip" :class="credentialChip(jellyfinKey).cls">{{ $t(credentialChip(jellyfinKey).label) }}</span>
        </div>
        <p class="share-meta">{{ jellyfinKey.detail || (jellyfinKey.configured ? $t("A Jellyfin API key is saved.") : $t("No Jellyfin API key saved yet.")) }}</p>
        <form class="form-stack" @submit.prevent="saveHomepageKey('jellyfin_api_key')">
          <label class="ui-field">{{ $t('API key') }}
            <input
              v-model="form.jellyfin_api_key"
              type="password"
              class="ui-input font-mono"
              autocomplete="off"
              :placeholder="jellyfinKey.configured ? $t('Saved — paste a new key to replace') : $t('Paste API key')"
            />
          </label>
          <div class="share-row">
            <button type="submit" class="ui-btn ui-btn-primary" :disabled="saving">{{ $t('Save API key') }}</button>
            <button v-if="jellyfinKey.configured" type="button" class="ui-btn ui-btn-ghost" :disabled="saving" @click="clearHomepageKey('jellyfin_api_key')">{{ $t('Clear key') }}</button>
          </div>
        </form>
      </div>
      <div class="glass-card settings-card">
        <div class="settings-card-head">
          <h3>{{ $t('Seerr API key') }}</h3>
          <p>
            {{ $t("Home search and requests use this key. The manager reads it from Seerr's settings.json when it can; otherwise copy it from Seerr Settings → General. Paste a new key to replace it.") }}
          </p>
        </div>
        <div class="setting-status">
          <span class="setting-chip" :class="credentialChip(seerrKey).cls">{{ $t(credentialChip(seerrKey).label) }}</span>
        </div>
        <p class="share-meta">{{ seerrKey.detail || (seerrKey.configured ? $t("A Seerr API key is saved.") : $t("No Seerr API key saved yet.")) }}</p>
        <form class="form-stack" @submit.prevent="saveHomepageKey('seerr_api_key')">
          <label class="ui-field">{{ $t('API key') }}
            <input
              v-model="form.seerr_api_key"
              type="password"
              class="ui-input font-mono"
              autocomplete="off"
              :placeholder="seerrKey.configured ? $t('Saved — paste a new key to replace') : $t('Paste API key')"
            />
          </label>
          <div class="share-row">
            <button type="submit" class="ui-btn ui-btn-primary" :disabled="saving">{{ $t('Save API key') }}</button>
            <button v-if="seerrKey.configured" type="button" class="ui-btn ui-btn-ghost" :disabled="saving" @click="clearHomepageKey('seerr_api_key')">{{ $t('Clear key') }}</button>
          </div>
        </form>
      </div>
    </template>

    <template v-else-if="section === 'diagnostics'">
      <div class="glass-card settings-card">
        <div class="settings-card-head">
          <h3>{{ $t('Widget troubleshooting') }}</h3>
          <p>
            {{ $t('Show empty calendar, downloads, and recently added tiles plus per-source skip notes. Saved on your profile. API keys are never shown.') }}
          </p>
        </div>
        <div class="ui-switch-row">
          <div class="ui-switch-copy">
            <strong>{{ $t('Explain empty widgets') }}</strong>
            <span>{{ $t('When on, Home explains why a widget is empty or failing. You can also add') }} <code>?debug=1</code> {{ $t('to the Home URL.') }}</span>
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
            {{ $t('Capture recent errors behind a time-limited URL for support. Secrets are redacted. The link expires after') }} {{ share.ttl_hours || 24 }} {{ $t('hours. Host dumps and process logs use the same switch, except from localhost which is always allowed for troubleshooting.') }}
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
            <button type="button" class="ui-btn ui-btn-ghost" @click="copyUrl">{{ copied ? $t("Copied") : $t("Copy") }}</button>
          </div>
          <p class="share-meta font-mono">{{ $t('Expires') }} {{ formatExpiry(share.expires_at) }}</p>
        </div>
      </div>
      <div class="glass-card settings-card">
        <div class="settings-card-head">
          <h3>{{ $t('Recent errors') }}</h3>
          <p>{{ $t('Last captured ERROR+ events. Shown from localhost, or while Support share is on.') }}</p>
        </div>
        <div v-if="!errors.length" class="share-idle">{{ share.active ? $t("No errors captured since startup.") : $t("Turn on Support share, or open Settings from localhost, to view captured errors.") }}</div>
        <pre v-else class="error-log font-mono">{{ errors.map(e => `[${e.timestamp}] ${e.level} ${e.source}\n${e.message}`).join('\n\n') }}</pre>
      </div>
    </template>
    <template v-else-if="section === 'about'">
      <div class="glass-card settings-card">
        <div class="settings-card-head">
          <h3>{{ $t('Install on this device') }}</h3>
          <p>{{ $t('Add the manager to the home screen like a phone or tablet app.') }}</p>
        </div>
        <p v-if="pwaStandalone" class="share-idle">{{ $t('This browser is already running as an installed app.') }}</p>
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
            {{ $t('Chrome or Edge: menu → Install app / Add to Home Screen. Android’s install prompt needs HTTPS (Cloudflare Tunnel or a reverse proxy). On a plain LAN HTTP URL, use the browser menu if Install is offered.') }}
          </p>
        </template>
      </div>
      <div class="glass-card settings-card">
        <div class="settings-card-head">
          <h3>{{ $t('Donate') }}</h3>
          <p>{{ $t('🤖 AI writes some code. I break it. We fix it together.') }}</p>
        </div>
        <p class="share-idle">{{ $t('Can’t spare a few bucks? Drop a star on GitHub instead. It feeds the ego, and that’s almost as good.') }}</p>
        <div class="account-donate-actions">
          <a
            class="ui-btn"
            href="https://www.paypal.com/donate/?business=P8CTXW8ER3PBY&no_recurring=0&item_name=Sponsor+My+Next+Bug&currency_code=EUR"
            target="_blank"
            rel="noopener noreferrer"
          >{{ $t('PayPal') }}</a>
          <a
            class="ui-btn"
            href="https://ko-fi.com/qballjos"
            target="_blank"
            rel="noopener noreferrer"
          >{{ $t('Ko-fi') }}</a>
        </div>
      </div>
    </template>
    </div>
  </section>
</template>

<style scoped src="./settingsPanel.css"></style>
<style scoped src="./settings/settingsForms.css"></style>
