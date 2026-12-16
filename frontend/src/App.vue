<script setup>
import { ref, computed, defineAsyncComponent, onMounted, onUnmounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import WizardPanel from './WizardPanel.vue'
import LogsModal from './LogsModal.vue'
import HealthModal from './HealthModal.vue'
import AppSettingsModal from './AppSettingsModal.vue'
import WallpaperLayer from './WallpaperLayer.vue'
import { uiStyle } from './uiStyle.js'
import AppLoader from './AppLoader.vue'
import MediaAccountView from './MediaAccountView.vue'
import { isLocale, readStoredLocale, t } from './i18n/index.js'
import { MEMBER_SETTINGS_PAGES } from './settingsNavigation.js'
import { homeEditing } from './homeLayout.js'
import { startGuardedInterval } from './pageVisible.js'
import { watchForNewVersion } from './appVersion.js'
import { apiRequest, applySession, clearSession, readJson, setUnauthorizedHandler } from './api.js'
import { clearHomeCache } from './homeSnapshotCache.js'
import { useToasts } from './useToasts.js'
import { canPromptInstall, promptInstall, subscribePwaInstall } from './pwaInstall.js'
import { brandTitle, brandHeaderUrl, brandHeaderLogoOnly, brandLogoUrl, loadBranding } from './branding.js'
import { migrateLocalVisualsIfNeeded, saveLocaleToProfile } from './visualsProfile.js'
import { lockThemeToSystem, unlockTheme } from './theme.js'
import { combinedServiceStatus, tunnelChip, vpnChip } from './statusChips.js'

const SettingsPanel = defineAsyncComponent(() => import('./SettingsPanel.vue'))
const HomepagePanel = defineAsyncComponent(() => import('./HomepagePanel.vue'))
const CatalogView = defineAsyncComponent(() => import('./CatalogView.vue'))
const AuthScreens = defineAsyncComponent(() => import('./AuthScreens.vue'))

const { toasts, showToast } = useToasts()
const showPwaInstall = ref(false)

const authStatus = ref({
  setup_required: false,
  authenticated: false,
  username: null,
  first_name: null,
  last_name: null,
  avatar_url: null,
})
const isMember = computed(() => authStatus.value.authenticated && authStatus.value.role === 'member')
const catalogApps = ref([])
const UPDATE_TOAST_KEY = 'amm-update-notice'
const updateStatus = ref({
  available: [],
  last_check_at: null,
  last_apply_at: null,
  paused: false,
  notify_enabled: false,
})
const backupStatus = ref({})
const applications = ref([])
const systemInfo = ref(null)
const hostArch = ref('')
const isLoadingData = ref(false)
const wizardCompleted = ref(true)
const wizardStatusLoaded = ref(false)
const authStatusKnown = ref(false)
const wiringRunning = ref(false)
const vpnLive = ref({})
const cloudflareLive = ref({})
const showHealthModal = ref(false)
const logApp = ref(null)
const settingsService = ref(null)

let stopLivePoll = null
let stopSlowPoll = null

const route = useRoute()
const router = useRouter()
const currentView = computed(() => {
  if (route.name === 'settings') return 'settings'
  if (route.name === 'catalog') return 'catalog'
  return 'home'
})

const transcodingAvailable = computed(() => systemInfo.value?.transcoding?.available)
const statusChips = computed(() =>
  [
    ['vpn', vpnChip(vpnLive.value)],
    ['tunnel', tunnelChip(cloudflareLive.value)],
  ]
    .filter(([, chip]) => chip)
    .map(([key, chip]) => ({ key, ...chip })),
)
const accountStatus = computed(() => combinedServiceStatus(statusChips.value))
const availableUpdates = computed(() => updateStatus.value.available || [])
const showUpdatesPill = computed(
  () =>
    authStatus.value.authenticated &&
    !isMember.value &&
    wizardCompleted.value &&
    !!updateStatus.value.notify_enabled &&
    availableUpdates.value.length > 0,
)
const updatesPillLabel = computed(() => {
  const n = availableUpdates.value.length
  return n === 1 ? '1 update' : `${n} updates`
})

function updateFingerprint(status) {
  return (status?.available || [])
    .map((row) => `${row.kind || 'catalog'}:${row.name}:${row.latest_version || row.latest_sha || ''}`)
    .sort()
    .join('|')
}

async function hasPushSubscription() {
  try {
    const registration = await navigator.serviceWorker?.getRegistration()
    return !!(await registration?.pushManager?.getSubscription())
  } catch (_) {
    return false
  }
}

async function maybeNotifyUpdates(status) {
  if (!status?.notify_enabled) return
  const items = status.available || []
  if (!items.length) return
  // A device subscribed to Web Push already gets update alerts from Settings → Notifications.
  if (await hasPushSubscription()) return
  const fingerprint = updateFingerprint(status)
  try {
    if (sessionStorage.getItem(UPDATE_TOAST_KEY) === fingerprint) return
    sessionStorage.setItem(UPDATE_TOAST_KEY, fingerprint)
  } catch (_) {
    // Without sessionStorage the toast may repeat; that is harmless.
  }
  const appliance = items.some((row) => row.kind === 'appliance')
  const catalog = items.filter((row) => row.kind !== 'appliance')
  let message = t('Updates available')
  if (catalog.length && appliance) {
    message = t('{count} app updates and a newer appliance image are available', { count: catalog.length })
  } else if (appliance) {
    message = t('A newer appliance image is available. Pull and recreate on the host.')
  } else if (catalog.length === 1) {
    const row = catalog[0]
    const version = row.latest_version ? ` ${row.latest_version}` : ''
    message = t('{name} is available', { name: `${row.display_name || row.name}${version}` })
  } else {
    message = t('{count} catalog updates are available', { count: catalog.length })
  }
  showToast(message, 'info')
}

setUnauthorizedHandler(() => {
  if (!authStatus.value.authenticated) return
  authStatus.value.authenticated = false
  clearSession()
  clearHomeCache()
  showToast(t('Session expired. Please log in again.'), 'warning')
})

function rememberLocale(data) {
  if (!data?.authenticated || isLocale(data.locale)) return
  const stored = readStoredLocale()
  if (stored) saveLocaleToProfile(stored).catch(() => {})
}

function onAuthStatus(data) {
  authStatusKnown.value = true
  authStatus.value = data
  applySession(data)
  if (data?.authenticated) {
    migrateLocalVisualsIfNeeded(data)
      .then(() => rememberLocale(data))
      .catch(() => {})
  }
}

async function onAuthSession(data) {
  authStatusKnown.value = true
  authStatus.value = {
    setup_required: false,
    authenticated: true,
    username: data.username,
    role: data.role || 'admin',
    account_id: data.account_id || null,
    first_name: data.first_name || null,
    last_name: data.last_name || null,
    avatar_url: data.avatar_url || null,
  }
  applySession(data)
  if (isMember.value) return
  await migrateLocalVisualsIfNeeded(data).catch(() => {})
  rememberLocale(data)
  await Promise.all([refreshDashboard(), fetchWizardStatus()])
}

async function handleLogout() {
  try {
    await apiRequest(isMember.value ? '/api/media-login/logout' : '/api/auth/logout', { method: 'POST' })
  } catch (_) {
    // Local sign-out proceeds even if the server session is already gone.
  }
  clearSession()
  clearHomeCache()
  authStatus.value.authenticated = false
  authStatus.value.username = null
  authStatus.value.first_name = null
  authStatus.value.last_name = null
  authStatus.value.avatar_url = null
  vpnLive.value = {}
  cloudflareLive.value = {}
  router.replace({ name: 'home' })
  showToast(t('Logged out successfully.'), 'info')
}

async function fetchCatalog() {
  try {
    const res = await apiRequest('/api/catalog')
    if (res.ok) {
      const data = await readJson(res)
      catalogApps.value = data.applications || []
      hostArch.value = data.host_architecture || ''
    }
  } catch (err) {
    console.error('Catalog fetch error:', err)
  }
}

async function fetchApplications() {
  try {
    const res = await apiRequest('/api/applications')
    if (res.ok) {
      const data = await readJson(res)
      applications.value = data.applications || []
    }
  } catch (err) {
    console.error('Applications fetch error:', err)
  }
}

async function fetchVpnStatus() {
  if (!authStatus.value.authenticated) return
  try {
    const res = await apiRequest('/api/vpn/status')
    if (res.ok) vpnLive.value = await readJson(res)
  } catch (err) {
    console.error('VPN status error:', err)
  }
}

async function fetchSystemInfo() {
  try {
    const res = await apiRequest('/api/system/info')
    if (res.ok) {
      systemInfo.value = await readJson(res)
      if (systemInfo.value?.vpn) vpnLive.value = systemInfo.value.vpn
      if (systemInfo.value?.cloudflare_tunnel) cloudflareLive.value = systemInfo.value.cloudflare_tunnel
    }
  } catch (err) {
    console.error('System info fetch error:', err)
  }
}

async function fetchWizardStatus() {
  try {
    const res = await apiRequest('/api/wizard/status')
    if (res.ok) {
      const data = await readJson(res)
      wizardCompleted.value = !!data.completed
    } else {
      wizardCompleted.value = true
    }
  } catch (err) {
    console.error('Wizard status error:', err)
    wizardCompleted.value = true
  } finally {
    wizardStatusLoaded.value = true
  }
}

function syncSetupTheme() {
  // Until auth status is known, stay on OS theme (covers first-run + loading).
  if (!authStatusKnown.value) {
    lockThemeToSystem()
    return
  }
  const setup = !!authStatus.value.setup_required
  const auth = !!authStatus.value.authenticated
  const wizardPending = auth && !isMember.value && (!wizardStatusLoaded.value || !wizardCompleted.value)
  if (setup || wizardPending) {
    lockThemeToSystem()
    return
  }
  unlockTheme()
}

watch(
  () => [
    authStatusKnown.value,
    authStatus.value.setup_required,
    authStatus.value.authenticated,
    isMember.value,
    wizardCompleted.value,
    wizardStatusLoaded.value,
  ],
  () => syncSetupTheme(),
  { immediate: true },
)

async function onWizardDone() {
  wizardCompleted.value = true
  unlockTheme()
  await router.replace({ name: 'home' })
  showToast(t('Setup finished. Catalog installs may continue in the background.'), 'success')
  await refreshDashboard()
}

function onSettingsSession(data) {
  applySession(data)
  if (data?.username) authStatus.value.username = data.username
  if (data && 'first_name' in data) authStatus.value.first_name = data.first_name || null
  if (data && 'last_name' in data) authStatus.value.last_name = data.last_name || null
  if (data && 'avatar_url' in data) authStatus.value.avatar_url = data.avatar_url || null
}

function onSettingsVpn(vpn) {
  if (vpn) vpnLive.value = vpn
  else fetchVpnStatus()
}

async function fetchUpdateStatus() {
  try {
    const [res, bak] = await Promise.all([apiRequest('/api/updates/status'), apiRequest('/api/backups')])
    if (res.ok) {
      const data = await readJson(res)
      updateStatus.value = data
      maybeNotifyUpdates(data)
    }
    if (bak.ok) backupStatus.value = (await readJson(bak)).schedule || {}
  } catch (err) {
    console.error('Update status error:', err)
  }
}

async function refreshDashboard() {
  isLoadingData.value = true
  try {
    // system/info already includes vpn — skip a separate vpn round-trip on load
    await Promise.all([fetchCatalog(), fetchApplications(), fetchSystemInfo(), fetchUpdateStatus()])
  } finally {
    isLoadingData.value = false
  }
}

function pollLiveStatus() {
  if (!authStatus.value.authenticated || isMember.value || !wizardCompleted.value) return
  if (currentView.value === 'catalog') {
    fetchApplications()
    fetchCatalog()
  }
  fetchVpnStatus()
}

function pollSlowStatus() {
  if (!authStatus.value.authenticated || isMember.value || !wizardCompleted.value) return
  if (!showHealthModal.value) fetchSystemInfo()
  fetchUpdateStatus()
}

function onHealthSystem(data) {
  systemInfo.value = data
  if (data?.vpn) vpnLive.value = data.vpn
  if (data?.cloudflare_tunnel) cloudflareLive.value = data.cloudflare_tunnel
}

function openCatalog() {
  router.push({ name: 'catalog' })
}

async function runAutomatedWiring() {
  wiringRunning.value = true
  try {
    const res = await apiRequest('/api/integrations/run', { method: 'POST' })
    if (res.ok) {
      const data = await readJson(res)
      showToast(t('Auto-Wire finished ({count} tasks)', { count: data.steps?.length || 0 }), 'success')
      await refreshDashboard()
    } else {
      showToast(t('Auto-Wire failed'), 'error')
    }
  } catch (err) {
    showToast(t('Auto-Wire error: {error}', { error: String(err) }), 'error')
  } finally {
    wiringRunning.value = false
  }
}

watch([isMember, () => route.fullPath], ([member]) => {
  if (!member) return
  if (route.name === 'catalog') router.replace({ name: 'home' })
  if (route.name === 'settings' && !MEMBER_SETTINGS_PAGES.some((page) => page.id === route.params.section)) {
    router.replace({ name: 'settings', params: { section: 'account' } })
  }
})

watch(currentView, (view) => {
  if (!authStatus.value.authenticated || isMember.value || !wizardCompleted.value) return
  if (view === 'catalog') {
    fetchApplications()
    fetchCatalog()
    fetchUpdateStatus()
  }
})

function refreshPwaInstall() {
  showPwaInstall.value = canPromptInstall()
}

async function installPwa() {
  const ok = await promptInstall()
  if (ok) showToast(t('App installed on this device.'), 'success')
}

let stopPwa = null
let stopVersionWatch = null
const newVersionReady = ref(false)

function reloadForNewVersion() {
  window.location.reload()
}

// The account menu closes on a click outside it and when the page changes.
function closeAccountMenu(event) {
  const menu = document.querySelector('.nav-account[open]')
  if (menu && !menu.contains(event?.target)) menu.removeAttribute('open')
}
watch(
  () => route.fullPath,
  () => closeAccountMenu(),
)

onMounted(() => {
  document.addEventListener('click', closeAccountMenu)
  loadBranding()
  refreshPwaInstall()
  stopPwa = subscribePwaInstall(refreshPwaInstall)
  stopLivePoll = startGuardedInterval(pollLiveStatus, 10000)
  stopSlowPoll = startGuardedInterval(pollSlowStatus, 45000)
  stopVersionWatch = watchForNewVersion(() => {
    newVersionReady.value = true
  })
})

onUnmounted(() => {
  document.removeEventListener('click', closeAccountMenu)
  if (stopPwa) stopPwa()
  if (stopLivePoll) stopLivePoll()
  if (stopSlowPoll) stopSlowPoll()
  if (stopVersionWatch) stopVersionWatch()
})
</script>

<template>
  <div class="app-container">
    <WallpaperLayer v-if="uiStyle !== 'cinema'" />
    <header class="top-nav">
      <div class="nav-brand glass-pill" :class="{ 'is-logo-only': brandHeaderLogoOnly }">
        <h1 v-if="brandHeaderLogoOnly" class="brand-image-title">
          <img :src="brandLogoUrl" :alt="brandTitle" />
        </h1>
        <template v-else>
          <div class="logo-orb">
            <img :src="brandHeaderUrl" alt="" class="brand-logo" />
          </div>
          <div class="brand-titles">
            <h1 class="brand-name" :title="brandTitle">{{ brandTitle }}</h1>
          </div>
        </template>
      </div>

      <nav
        v-if="authStatus.authenticated && (isMember || wizardCompleted)"
        class="nav-tabs glass-pill"
        :aria-label="$t('Pages')"
      >
        <RouterLink
          :to="{ name: 'home', query: route.name === 'home' ? route.query : {} }"
          class="metric-pill metric-pill-action"
          :class="{ 'is-active': currentView === 'home' }"
          :title="$t('Home')"
        >
          {{ $t('Home') }}
        </RouterLink>
        <RouterLink
          v-if="!isMember"
          :to="{ name: 'catalog', query: route.name === 'catalog' ? route.query : {} }"
          class="metric-pill metric-pill-action"
          :class="{ 'is-active': currentView === 'catalog' }"
          :title="$t('Install and manage applications')"
        >
          {{ $t('Catalog') }}
        </RouterLink>
        <RouterLink
          :to="
            route.name === 'settings'
              ? { name: 'settings', params: { section: route.params.section } }
              : { name: 'settings', params: { section: 'account' } }
          "
          class="metric-pill metric-pill-action"
          :class="{ 'is-active': currentView === 'settings' }"
          :title="$t('Appliance settings')"
        >
          {{ $t('Settings') }}
        </RouterLink>
        <template v-if="currentView === 'home'">
          <span class="nav-tabs-divider" aria-hidden="true"></span>
          <button
            type="button"
            class="metric-pill metric-pill-action nav-edit-btn"
            :class="{ 'is-active': homeEditing }"
            :aria-pressed="homeEditing"
            :title="homeEditing ? $t('Done arranging Home') : $t('Edit the Home layout')"
            :aria-label="homeEditing ? $t('Done arranging Home') : $t('Edit the Home layout')"
            @click="homeEditing = !homeEditing"
          >
            <svg
              v-if="!homeEditing"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="2"
              stroke-linecap="round"
              stroke-linejoin="round"
              aria-hidden="true"
            >
              <rect x="3" y="3" width="8" height="9" rx="2" />
              <rect x="13" y="3" width="8" height="5" rx="2" />
              <rect x="13" y="12" width="8" height="9" rx="2" />
              <rect x="3" y="16" width="8" height="5" rx="2" />
            </svg>
            <svg
              v-else
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="2.4"
              stroke-linecap="round"
              stroke-linejoin="round"
              aria-hidden="true"
            >
              <path d="M5 12.5l4.5 4.5L19 7.5" />
            </svg>
          </button>
        </template>
      </nav>

      <div class="nav-tools">
        <div class="nav-metrics" :class="{ 'nav-metrics-authenticated': authStatus.authenticated }">
          <RouterLink
            v-if="showUpdatesPill"
            :to="{ name: 'settings', params: { section: 'updates' } }"
            class="metric-pill is-updates"
            :title="$t('Open Settings → Updates')"
          >
            <span class="metric-val font-mono">{{ updatesPillLabel }}</span>
          </RouterLink>
          <button
            v-if="authStatus.authenticated && !isMember && currentView === 'catalog'"
            @click="runAutomatedWiring"
            class="metric-pill metric-pill-action"
            :disabled="wiringRunning"
            :title="$t('Wire installed apps to each other')"
            :aria-label="$t('Auto-Wire')"
            :aria-busy="wiringRunning"
          >
            <span v-if="wiringRunning" class="spinner spinner-sm"></span>
            <span v-else
              >⚡ <span class="hide-compact">{{ $t('Auto-Wire') }}</span></span
            >
          </button>
        </div>

        <details
          v-if="authStatus.authenticated"
          class="nav-account"
          @keydown.esc="
            ($event.currentTarget.removeAttribute('open'),
            $event.currentTarget.querySelector('summary')?.focus())
          "
        >
          <summary
            class="glass-pill"
            :aria-label="
              [
                $t('{name} account', { name: authStatus.username }),
                ...(!isMember && wizardCompleted ? statusChips.map((chip) => chip.title) : []),
              ].join('. ')
            "
          >
            <span v-if="!isMember && wizardCompleted && accountStatus" class="nav-account-status">
              <span class="status-chip" :data-tone="accountStatus.tone" :title="accountStatus.title">
                <span class="status-dot" aria-hidden="true"></span>
              </span>
            </span>
            <span class="user-avatar" aria-hidden="true">
              <img v-if="authStatus.avatar_url" :src="authStatus.avatar_url" alt="" class="user-avatar-img" />
              <template v-else>{{ authStatus.username?.[0]?.toUpperCase() || 'A' }}</template>
            </span>
            <svg
              class="nav-account-chevron"
              width="12"
              height="12"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="2"
              aria-hidden="true"
            >
              <path d="m6 9 6 6 6-6" />
            </svg>
          </summary>
          <div class="nav-account-menu glass-popover">
            <RouterLink
              v-if="isMember || wizardCompleted"
              :to="{ name: 'settings', params: { section: 'account' } }"
              class="metric-pill metric-pill-action"
              @click="$event.currentTarget.closest('details').removeAttribute('open')"
              >{{ authStatus.username }} · {{ $t('Account') }}</RouterLink
            >
            <template v-if="!isMember && wizardCompleted">
              <RouterLink
                v-for="chip in statusChips"
                :key="chip.key"
                :to="{ name: 'settings', params: { section: 'vpn' } }"
                class="metric-pill status-chip"
                :data-tone="chip.tone"
                :title="chip.title"
                :aria-label="chip.title"
                @click="$event.currentTarget.closest('details').removeAttribute('open')"
              >
                <span class="status-dot" aria-hidden="true"></span>
                <span>{{ chip.label }}</span>
              </RouterLink>
            </template>
            <div
              v-if="!isMember && transcodingAvailable"
              class="metric-pill nav-account-info"
              :title="$t('Hardware transcoding available')"
            >
              <span class="status-dot" aria-hidden="true"></span>
              <span>{{ $t('GPU · hardware transcoding') }}</span>
            </div>
            <RouterLink
              v-if="showUpdatesPill"
              :to="{ name: 'settings', params: { section: 'updates' } }"
              class="metric-pill is-updates nav-account-phone-only"
              @click="$event.currentTarget.closest('details').removeAttribute('open')"
              >{{ updatesPillLabel }}</RouterLink
            >
            <button
              v-if="!isMember && currentView === 'catalog'"
              @click="runAutomatedWiring"
              class="metric-pill metric-pill-action nav-account-phone-only"
              :disabled="wiringRunning"
              :title="$t('Wire installed apps to each other')"
            >
              <span v-if="wiringRunning" class="spinner spinner-sm"></span>
              <span v-else>⚡</span>
              {{ $t('Auto-Wire') }}
            </button>
            <button
              v-if="showPwaInstall"
              type="button"
              class="metric-pill metric-pill-action"
              @click="installPwa"
            >
              {{ $t('Install app') }}
            </button>
            <button type="button" @click="handleLogout" class="metric-pill metric-pill-action">
              {{ $t('Log out') }}
            </button>
          </div>
        </details>
      </div>
    </header>

    <main class="content-wrapper">
      <AuthScreens v-if="!authStatus.authenticated" @status="onAuthStatus" @session="onAuthSession" />
      <MediaAccountView
        v-else-if="isMember"
        :settings="currentView === 'settings'"
        :account-id="authStatus.account_id"
        :section="String(route.params.section || 'account')"
        @session="onSettingsSession"
      />
      <section v-else-if="!wizardStatusLoaded" class="auth-card-wrapper animate-fade">
        <AppLoader :label="$t('Loading setup')" />
      </section>
      <WizardPanel v-else-if="!wizardCompleted" @done="onWizardDone" />
      <div v-else class="dashboard-layout animate-fade">
        <SettingsPanel
          v-if="currentView === 'settings'"
          :system-info="systemInfo"
          :host-arch="hostArch"
          @session="onSettingsSession"
          @updates="fetchUpdateStatus"
          @vpn="onSettingsVpn"
        />
        <HomepagePanel
          v-else-if="currentView === 'home'"
          :system-info="systemInfo"
          :username="authStatus.username || ''"
          :first-name="authStatus.first_name || ''"
          @manage="openCatalog"
        />
        <CatalogView
          v-else
          :catalog-apps="catalogApps"
          :applications="applications"
          :system-info="systemInfo"
          :update-status="updateStatus"
          :backup-status="backupStatus"
          :is-loading-data="isLoadingData"
          :refresh-dashboard="refreshDashboard"
          :fetch-applications="fetchApplications"
          :show-health-modal="showHealthModal"
          @open-logs="logApp = $event"
          @open-settings="settingsService = $event"
          @open-health="showHealthModal = true"
        />
      </div>
    </main>

    <LogsModal v-if="logApp" :app="logApp" @close="logApp = null" />
    <HealthModal
      v-if="showHealthModal"
      :system-info="systemInfo"
      :catalog-apps="catalogApps"
      @close="showHealthModal = false"
      @system-info="onHealthSystem"
    />
    <AppSettingsModal
      v-if="settingsService"
      :service="settingsService"
      :system-info="systemInfo"
      @close="settingsService = null"
      @saved="refreshDashboard"
    />

    <div class="toast-container" aria-live="polite">
      <div v-if="newVersionReady" class="toast-pill toast-update glass-popover animate-slide-in">
        <span>{{ $t('A new version is available.') }}</span>
        <button type="button" class="ui-btn ui-btn-primary" @click="reloadForNewVersion">
          {{ $t('Reload') }}
        </button>
      </div>
      <div
        v-for="t in toasts"
        :key="t.id"
        class="toast-pill glass-popover animate-slide-in"
        :class="'toast-' + t.type"
      >
        <span>{{ t.message }}</span>
      </div>
    </div>
  </div>
</template>
