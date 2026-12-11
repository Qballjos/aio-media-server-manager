<script setup>
import { useI18n } from 'vue-i18n'
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { apiError, apiRequest, readJson } from './api.js'
import { appWebUrl } from './appWebUrl.js'
import { openApp } from './appOpen.js'
import { copyText } from './clipboard.js'
import { useToasts } from './useToasts.js'
import UiSelect from './UiSelect.vue'

const { t } = useI18n()

const props = defineProps({
  service: { type: Object, default: null },
  systemInfo: { type: Object, default: null },
})
const emit = defineEmits(['close', 'saved'])
const { showToast } = useToasts()

const settingsApp = computed(() => props.service)
const settingsDialog = ref(null)
let returnFocus = null
function dialogKeydown(event) {
  if (event.key === 'Escape') {
    event.preventDefault()
    closeAppSettings()
  }
  if (event.key !== 'Tab') return
  const controls = [
    ...(settingsDialog.value?.querySelectorAll(
      'button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), a[href], [tabindex="0"]',
    ) || []),
  ].filter((element) => element.getClientRects().length)
  const first = controls[0]
  const last = controls[controls.length - 1]
  if (!first) {
    event.preventDefault()
    return
  }
  if (
    event.shiftKey &&
    (document.activeElement === first || document.activeElement === settingsDialog.value)
  ) {
    event.preventDefault()
    last.focus()
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault()
    first.focus()
  }
}
onBeforeUnmount(() => returnFocus?.isConnected && returnFocus.focus())
const openUiUrl = computed(() => {
  const service = props.service
  if (!service?.name || !service?.port) return ''
  if (service.webUrl) return service.webUrl
  const row = (props.systemInfo?.public_app_hostnames || {})[service.name]
  return appWebUrl({
    appName: service.name,
    port: service.port,
    baseDomain: props.systemInfo?.public_app_base_domain || '',
    subdomain: row && row.enabled ? row.subdomain : '',
  })
})
const settingsForm = ref({
  port: 0,
  autostart: true,
  vuetorrent: false,
  plexBeta: false,
  apiKey: '',
  recyclarrYaml: '',
  recyclarrOriginalYaml: '',
  recyclarrNaming: 'plex',
  recyclarrPrefs: {},
})
const settingsMeta = ref(null)
const recyclarrMeta = ref(null)
const settingsLoading = ref(false)
const settingsError = ref('')

const actionLoading = ref({})
const vuetorrentUpdating = ref(false)
const setupTokenCopied = ref(false)

async function loadSettings(service) {
  settingsError.value = ''
  settingsLoading.value = true
  try {
    const res = await apiRequest(`/api/applications/${service.name}/settings`)
    const data = await readJson(res)
    if (!res.ok) {
      settingsError.value = apiError(data, t('Could not load settings.'))
      settingsMeta.value = null
      settingsForm.value = { port: service.port, autostart: service.autostart }
      return
    }
    settingsMeta.value = data
    settingsForm.value = {
      port: data.port,
      autostart: data.autostart,
      vuetorrent: !!data.vuetorrent,
      plexBeta: !!data.plex_beta,
      apiKey: '',
      recyclarrYaml: '',
      recyclarrOriginalYaml: '',
      recyclarrNaming: 'plex',
      recyclarrPrefs: {},
    }
    recyclarrMeta.value = null
    setupTokenCopied.value = false
    if (service.name === 'recyclarr') {
      const rec = await apiRequest('/api/recyclarr')
      const recData = await readJson(rec)
      if (rec.ok) {
        recyclarrMeta.value = recData
        settingsForm.value.recyclarrYaml = recData.yaml || ''
        settingsForm.value.recyclarrOriginalYaml = recData.yaml || ''
        settingsForm.value.recyclarrNaming = recData.prefs?.naming || 'plex'
        settingsForm.value.recyclarrPrefs = { ...(recData.prefs || {}) }
      }
    }
  } catch (err) {
    settingsError.value = err.message || t('Could not load settings.')
  } finally {
    settingsLoading.value = false
  }
}

function closeAppSettings() {
  settingsMeta.value = null
  recyclarrMeta.value = null
  settingsError.value = ''
  emit('close')
}

async function updateVueTorrent() {
  if (!settingsApp.value || settingsApp.value.name !== 'qbittorrent') return
  vuetorrentUpdating.value = true
  settingsError.value = ''
  try {
    const res = await apiRequest(`/api/applications/qbittorrent/settings`, {
      method: 'PATCH',
      body: JSON.stringify({ vuetorrent: true, vuetorrent_update: true, restart: true }),
    })
    const data = await readJson(res)
    if (!res.ok) {
      settingsError.value = apiError(data, t('Could not update VueTorrent.'))
      return
    }
    settingsForm.value.vuetorrent = true
    settingsMeta.value = data
    showToast(
      data.vuetorrent_version
        ? t('VueTorrent updated to {version}', { version: data.vuetorrent_version })
        : t('VueTorrent updated'),
      'success',
    )
    emit('saved')
  } catch (err) {
    settingsError.value = err.message || t('Could not update VueTorrent.')
  } finally {
    vuetorrentUpdating.value = false
  }
}

async function saveAppSettings() {
  if (!settingsApp.value) return
  settingsLoading.value = true
  settingsError.value = ''
  try {
    if (settingsApp.value.name === 'recyclarr') {
      if (!recyclarrMeta.value) {
        settingsError.value = t('Could not load Recyclarr config.')
        return
      }
      const yamlChanged = settingsForm.value.recyclarrYaml !== settingsForm.value.recyclarrOriginalYaml
      if (yamlChanged) {
        const rec = await apiRequest('/api/recyclarr', {
          method: 'PUT',
          body: JSON.stringify({ yaml: settingsForm.value.recyclarrYaml }),
        })
        const recData = await readJson(rec)
        if (!rec.ok) {
          settingsError.value = apiError(recData, t('Could not save Recyclarr YAML.'))
          return
        }
      } else {
        const rec = await apiRequest('/api/recyclarr', {
          method: 'PATCH',
          body: JSON.stringify({
            sonarr_web_1080p: !!settingsForm.value.recyclarrPrefs.sonarr_web_1080p,
            sonarr_older_tv: !!settingsForm.value.recyclarrPrefs.sonarr_older_tv,
            sonarr_web_2160p: !!settingsForm.value.recyclarrPrefs.sonarr_web_2160p,
            sonarr_anime: !!settingsForm.value.recyclarrPrefs.sonarr_anime,
            radarr_hd: !!settingsForm.value.recyclarrPrefs.radarr_hd,
            radarr_anime: !!settingsForm.value.recyclarrPrefs.radarr_anime,
            radarr_uhd: !!settingsForm.value.recyclarrPrefs.radarr_uhd,
            manual_override: !!settingsForm.value.recyclarrPrefs.manual_override,
            naming: settingsForm.value.recyclarrNaming,
          }),
        })
        const recData = await readJson(rec)
        if (!rec.ok) {
          settingsError.value = apiError(recData, t('Could not save Recyclarr profiles.'))
          return
        }
      }
      showToast(t('Saved Recyclarr TRaSH config'), 'success')
      closeAppSettings()
      emit('saved')
      return
    }
    const payload = {
      port: Number(settingsForm.value.port),
      autostart: settingsForm.value.autostart,
      restart: true,
    }
    if (settingsApp.value.name === 'qbittorrent') {
      payload.vuetorrent = !!settingsForm.value.vuetorrent
    }
    if (settingsApp.value.name === 'plex') {
      payload.plex_beta = !!settingsForm.value.plexBeta
    }
    if (
      ['jellyfin', 'seerr', 'cleanuparr'].includes(settingsApp.value.name) &&
      String(settingsForm.value.apiKey || '').trim()
    ) {
      payload.api_key = String(settingsForm.value.apiKey).trim()
    }
    const res = await apiRequest(`/api/applications/${settingsApp.value.name}/settings`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    })
    const data = await readJson(res)
    if (!res.ok) {
      settingsError.value = apiError(data, t('Could not save settings.'))
      return
    }
    const sync = data.cloudflare_tunnel_sync
    let msg = data.restarted
      ? t('Saved {app} and restarted on port {port}', { app: data.display_name, port: data.port })
      : t('Saved {app} settings', { app: data.display_name })
    if (sync && !sync.skipped) {
      if (sync.ok) {
        msg +=
          ' · ' + t('Cloudflare tunnel updated ({hostname})', { hostname: sync.hostname || t('hostname') })
        showToast(msg, 'success')
      } else {
        showToast(msg, 'success')
        showToast(sync.detail || t('Cloudflare tunnel port sync failed.'), 'error')
      }
    } else if (sync?.skipped && sync.detail && /API token/i.test(sync.detail)) {
      showToast(msg, 'success')
      showToast(sync.detail, 'error')
    } else {
      showToast(msg, 'success')
    }
    closeAppSettings()
    emit('saved')
  } catch (err) {
    settingsError.value = err.message || t('Could not save settings.')
  } finally {
    settingsLoading.value = false
  }
}

async function copySetupToken() {
  const token = settingsMeta.value?.setup_token
  if (!token) return
  settingsError.value = ''
  try {
    await copyText(token)
    setupTokenCopied.value = true
    showToast(t('Setup token copied'), 'success')
    setTimeout(() => {
      setupTokenCopied.value = false
    }, 2500)
  } catch {
    const field = document.getElementById('neutarr-setup-token')
    if (field && typeof field.select === 'function') {
      field.focus()
      field.select()
    }
    settingsError.value = t('Copy failed. The token is selected — press Cmd/Ctrl+C.')
  }
}

async function resetRecyclarrDefaults() {
  settingsLoading.value = true
  settingsError.value = ''
  try {
    const rec = await apiRequest('/api/recyclarr/reset', { method: 'POST' })
    const recData = await readJson(rec)
    if (!rec.ok) {
      settingsError.value = apiError(recData, t('Could not reset Recyclarr.'))
      return
    }
    recyclarrMeta.value = recData
    settingsForm.value.recyclarrYaml = recData.yaml || ''
    settingsForm.value.recyclarrOriginalYaml = recData.yaml || ''
    settingsForm.value.recyclarrNaming = recData.prefs?.naming || 'plex'
    settingsForm.value.recyclarrPrefs = { ...(recData.prefs || {}) }
    showToast(t('Restored TRaSH Recyclarr defaults'), 'success')
  } catch (err) {
    settingsError.value = err.message || t('Could not reset Recyclarr.')
  } finally {
    settingsLoading.value = false
  }
}

async function syncRecyclarr() {
  actionLoading.value.recyclarr = 'sync'
  try {
    const res = await apiRequest('/api/recyclarr/sync', { method: 'POST' })
    const data = await readJson(res)
    if (!res.ok) {
      showToast(apiError(data, t('Recyclarr sync failed')), 'error')
      return
    }
    showToast(t('Recyclarr sync finished'), 'success')
  } catch (err) {
    showToast(err.message || t('Recyclarr sync failed'), 'error')
  } finally {
    delete actionLoading.value.recyclarr
  }
}

watch(
  () => props.service,
  async (service, previous) => {
    if (service) {
      if (!previous) returnFocus = document.activeElement
      loadSettings(service)
      await nextTick()
      settingsDialog.value?.querySelector('.btn-close')?.focus()
    } else {
      await nextTick()
      if (returnFocus?.isConnected) returnFocus.focus()
      returnFocus = null
    }
  },
  { immediate: true },
)
</script>

<template>
  <div v-if="settingsApp" class="modal-backdrop" @click.self="closeAppSettings">
    <div
      ref="settingsDialog"
      role="dialog"
      aria-modal="true"
      aria-labelledby="app-settings-title"
      tabindex="-1"
      @keydown="dialogKeydown"
      class="settings-modal glass-dialog animate-scale"
      :class="{ 'settings-modal-wide': settingsApp.name === 'recyclarr' }"
    >
      <div class="modal-header">
        <div class="modal-title-group">
          <h3 id="app-settings-title">{{ $t('Settings for {name}', { name: settingsApp.displayName }) }}</h3>
          <span class="font-mono text-dim">({{ settingsApp.name }})</span>
        </div>
        <button
          type="button"
          class="btn-icon btn-close"
          :title="$t('Close')"
          :aria-label="$t('Close')"
          @click="closeAppSettings"
        >
          ×
        </button>
      </div>
      <div v-if="settingsError" class="ui-alert ui-alert-error">{{ settingsError }}</div>
      <form class="app-settings-form" @submit.prevent="saveAppSettings">
        <div class="app-settings-body">
          <template v-if="settingsApp.name === 'recyclarr' && recyclarrMeta">
            <label class="ui-field"
              ><span
                ><input type="checkbox" v-model="settingsForm.recyclarrPrefs.manual_override" />
                {{ $t('Manual configuration — preserve my YAML exactly') }}</span
              ><small>{{
                $t(
                  'Automatic generation and endpoint changes are paused while enabled. Save to apply. Edited YAML automatically enables manual mode.',
                )
              }}</small></label
            >
            <p class="settings-hint">
              {{
                $t(
                  'Official TRaSH Guides profiles via Recyclarr v8. HD is on by default; 4K is opt-in. Saving profile checkboxes regenerates YAML. Editing YAML marks the file as custom until you reset.',
                )
              }}
            </p>
            <p v-if="recyclarrMeta.yaml_path" class="settings-hint font-mono">
              {{ recyclarrMeta.yaml_path }}
            </p>
            <label v-for="profile in recyclarrMeta.profiles" :key="profile.id" class="ui-switch-row">
              <div class="ui-switch-copy">
                <strong>{{ profile.label }}</strong>
                <a :href="profile.guide" target="_blank" rel="noopener noreferrer" class="link-btn">{{
                  $t('Guide')
                }}</a>
              </div>
              <button
                type="button"
                class="ui-switch"
                role="switch"
                :aria-checked="settingsForm.recyclarrPrefs[profile.id] ? 'true' : 'false'"
                @click="settingsForm.recyclarrPrefs[profile.id] = !settingsForm.recyclarrPrefs[profile.id]"
              >
                <span class="ui-switch-thumb"></span>
              </button>
            </label>
            <label class="ui-field">
              {{ $t('Folder naming') }}
              <UiSelect
                v-model="settingsForm.recyclarrNaming"
                :options="
                  (recyclarrMeta.naming_options || []).map((opt) => ({ value: opt.id, label: opt.label }))
                "
              />
            </label>
            <label class="ui-field">
              recyclarr.yml
              <textarea
                v-model="settingsForm.recyclarrYaml"
                class="ui-input font-mono recyclarr-yaml"
                spellcheck="false"
              />
            </label>
            <p
              v-if="
                recyclarrMeta.user_edited || settingsForm.recyclarrYaml !== settingsForm.recyclarrOriginalYaml
              "
              class="settings-hint"
            >
              {{
                $t(
                  'Custom YAML is kept as-is on Save. Profile checkboxes apply only when the YAML is unchanged.',
                )
              }}
            </p>
          </template>
          <template v-else>
            <label class="ui-field">
              {{ $t('Listen port') }}
              <input
                v-model.number="settingsForm.port"
                class="ui-input font-mono"
                type="number"
                min="1024"
                max="65535"
                required
              />
            </label>
            <p v-if="settingsMeta?.default_port" class="settings-hint">
              {{ $t('Default is') }} {{ settingsMeta.default_port }}.
              <button type="button" class="link-btn" @click="settingsForm.port = settingsMeta.default_port">
                {{ $t('Reset') }}
              </button>
            </p>
            <p v-if="openUiUrl" class="settings-hint">
              {{ $t('Open UI:') }}
              <a
                :href="openUiUrl"
                target="_blank"
                rel="noopener noreferrer"
                class="link-btn font-mono"
                @click="openApp($event, service.name, openUiUrl)"
                >{{ openUiUrl }}</a
              >
            </p>
            <div v-if="settingsApp.name === 'neutarr'" class="ui-field-block">
              <label class="ui-field">
                {{ $t('First-run setup token') }}
                <span class="setup-token-row">
                  <input
                    id="neutarr-setup-token"
                    class="ui-input font-mono"
                    type="text"
                    readonly
                    :value="settingsMeta?.setup_token || ''"
                    :placeholder="$t('Appears after NeutArr starts, until setup finishes')"
                  />
                  <button
                    type="button"
                    class="ui-btn ui-btn-ghost"
                    :disabled="!settingsMeta?.setup_token"
                    @click="copySetupToken"
                  >
                    {{ setupTokenCopied ? $t('Copied') : $t('Copy') }}
                  </button>
                </span>
              </label>
              <p class="settings-hint">
                {{
                  $t(
                    "NeutArr writes this the first time it starts. Paste it into NeutArr's setup screen. The token is removed after the account is created.",
                  )
                }}
              </p>
            </div>
            <div v-if="settingsMeta?.daemon !== false" class="ui-switch-row">
              <div class="ui-switch-copy">
                <strong>{{ $t('Start with the manager') }}</strong>
                <span>{{
                  $t('When on, this app starts after the appliance boots if it is installed.')
                }}</span>
              </div>
              <button
                type="button"
                class="ui-switch"
                role="switch"
                :aria-checked="settingsForm.autostart ? 'true' : 'false'"
                @click="settingsForm.autostart = !settingsForm.autostart"
              >
                <span class="ui-switch-thumb"></span>
              </button>
            </div>
            <ul
              v-if="settingsApp.name === 'cleanuparr' && settingsMeta?.notes?.length"
              class="app-settings-notes"
            >
              <li v-for="note in settingsMeta.notes" :key="note">{{ $t(note) }}</li>
            </ul>
            <div v-if="['jellyfin', 'seerr', 'cleanuparr'].includes(settingsApp.name)" class="ui-field-block">
              <label class="ui-field">
                {{ settingsMeta?.display_name || settingsApp.name }} {{ $t('API key') }}
                <input
                  v-model="settingsForm.apiKey"
                  class="ui-input font-mono"
                  type="password"
                  autocomplete="off"
                  :placeholder="
                    settingsMeta?.api_key_configured
                      ? $t('Saved — paste a new key to replace')
                      : settingsApp.name === 'cleanuparr'
                        ? $t('Account → API Key')
                        : settingsApp.name === 'seerr'
                          ? $t('Settings → General → API Key')
                          : $t('Dashboard → API Keys')
                  "
                />
              </label>
              <p class="settings-hint">
                {{ $t('Optional. Saved keys are used for') }}
                {{
                  settingsApp.name === 'cleanuparr'
                    ? $t('Automatic app connections')
                    : settingsApp.name === 'seerr'
                      ? $t('Home search and requests')
                      : $t('Recently added')
                }}{{ $t('. Leave empty to keep the current key.') }}
              </p>
            </div>
            <div v-if="settingsApp.name === 'plex'" class="ui-switch-row">
              <div class="ui-switch-copy">
                <strong>{{ $t('Plex Pass beta releases') }}</strong>
                <span>{{
                  $t(
                    'Update to Plex Pass beta builds instead of stable ones. Needs a Plex Pass account signed in on the server.',
                  )
                }}</span>
              </div>
              <button
                type="button"
                class="ui-switch"
                role="switch"
                :aria-checked="settingsForm.plexBeta ? 'true' : 'false'"
                @click="settingsForm.plexBeta = !settingsForm.plexBeta"
              >
                <span class="ui-switch-thumb"></span>
              </button>
            </div>
            <div v-if="settingsApp.name === 'qbittorrent'" class="ui-switch-row">
              <div class="ui-switch-copy">
                <strong>{{ $t('VueTorrent WebUI') }}</strong>
                <span>
                  {{ $t('On by default. Uses') }}
                  <a href="https://github.com/VueTorrent/VueTorrent" target="_blank" rel="noopener noreferrer"
                    >VueTorrent</a
                  >
                  {{
                    $t(
                      'instead of the stock qBittorrent WebUI. Turn off for the stock UI. Turning back on re-downloads the latest release. Sonarr, Radarr, and Lidarr still use the same WebAPI.',
                    )
                  }}
                </span>
                <span v-if="settingsMeta?.vuetorrent_version" class="settings-hint">
                  {{ $t('Installed') }} {{ settingsMeta?.vuetorrent_version }}
                </span>
                <button
                  v-if="settingsForm.vuetorrent"
                  type="button"
                  class="ui-btn ui-btn-ghost"
                  style="margin-top: 0.4rem; align-self: flex-start"
                  :disabled="vuetorrentUpdating || settingsLoading"
                  @click="updateVueTorrent"
                >
                  {{ vuetorrentUpdating ? $t('Updating VueTorrent…') : $t('Update VueTorrent') }}
                </button>
              </div>
              <button
                type="button"
                class="ui-switch"
                role="switch"
                :aria-checked="settingsForm.vuetorrent ? 'true' : 'false'"
                :disabled="vuetorrentUpdating"
                @click="settingsForm.vuetorrent = !settingsForm.vuetorrent"
              >
                <span class="ui-switch-thumb"></span>
              </button>
            </div>
            <dl v-if="settingsMeta" class="app-settings-dl font-mono">
              <div>
                <dt>{{ $t('Config') }}</dt>
                <dd>{{ settingsMeta.config_dir }}</dd>
              </div>
              <div>
                <dt>{{ $t('Install') }}</dt>
                <dd>{{ settingsMeta.install_dir }}</dd>
              </div>
              <div>
                <dt>{{ $t('Health') }}</dt>
                <dd>{{ settingsMeta.health_url }}</dd>
              </div>
            </dl>
            <ul
              v-if="settingsApp.name !== 'cleanuparr' && settingsMeta?.notes?.length"
              class="app-settings-notes"
            >
              <li v-for="note in settingsMeta.notes" :key="note">{{ $t(note) }}</li>
            </ul>
          </template>
        </div>
        <div class="wizard-nav app-settings-actions">
          <button type="button" class="ui-btn ui-btn-ghost" @click="closeAppSettings">
            {{ $t('Cancel') }}
          </button>
          <button
            v-if="settingsApp.name === 'recyclarr'"
            type="button"
            class="ui-btn ui-btn-ghost"
            :disabled="settingsLoading"
            @click="resetRecyclarrDefaults"
          >
            {{ $t('Restore TRaSH defaults') }}
          </button>
          <button
            v-if="settingsApp.name === 'recyclarr'"
            type="button"
            class="ui-btn ui-btn-ghost"
            :disabled="settingsLoading || !!actionLoading.recyclarr"
            @click="syncRecyclarr"
          >
            {{ $t('Sync now') }}
          </button>
          <button type="submit" class="ui-btn ui-btn-primary" :disabled="settingsLoading">
            {{ settingsLoading ? $t('Saving…') : $t('Save') }}
          </button>
        </div>
      </form>
    </div>
  </div>
</template>
