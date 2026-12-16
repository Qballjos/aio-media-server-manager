<script setup>
import { computed, inject } from 'vue'
import { useI18n } from 'vue-i18n'
import UiSelect from '../UiSelect.vue'

const props = defineProps({
  systemInfo: { type: Object, default: null },
  hostArch: { type: String, default: '' },
})
const { t } = useI18n()
const { form, snapshot, saving, patchSettings, formatBytes, versionText, buildSha, timezoneOptions } =
  inject('settings')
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
const storageRows = computed(() => Object.entries(storage.value).map(([label, info]) => ({ label, ...info })))
const hardlinks = computed(() => {
  const flag = storage.value?.download_dir?.hardlinks_supported
  if (flag === undefined) return null
  return flag !== false
})

const STORAGE_LABELS = { config_dir: 'Configuration', download_dir: 'Downloads', media_dir: 'Media' }
const ARCH_NAMES = {
  x86_64: 'x86_64 (amd64)',
  amd64: 'x86_64 (amd64)',
  aarch64: 'aarch64 (arm64)',
  arm64: 'aarch64 (arm64)',
}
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
</script>

<template>
  <div class="glass-card settings-card">
    <div class="settings-card-head">
      <h3>{{ $t('Time and logging') }}</h3>
      <p>{{ $t('Timezone for backups, updates, and logs. Log level applies immediately.') }}</p>
    </div>
    <form
      class="form-stack"
      @submit.prevent="patchSettings({ timezone: form.timezone, log_level: form.log_level })"
    >
      <label class="ui-field"
        >{{ $t('Timezone') }}
        <UiSelect
          v-model="form.timezone"
          searchable
          :search-placeholder="$t('Search')"
          :empty-label="$t('No matches')"
          :aria-label="$t('Timezone')"
          :options="timezoneOptions"
        />
      </label>
      <label class="ui-field"
        >{{ $t('Log level') }}
        <UiSelect
          v-model="form.log_level"
          :options="LOG_LEVELS.map((level) => ({ value: level.value, label: $t(level.label) }))"
        />
      </label>
      <button type="submit" class="ui-btn ui-btn-primary" :disabled="saving">{{ $t('Save') }}</button>
    </form>
    <p class="share-idle">
      {{ $t('Manager listen address') }} {{ snapshot.api_host }}:{{ snapshot.api_port }}
      {{ $t('is compose/env only.') }}
    </p>
  </div>
  <div class="glass-card settings-card">
    <div class="settings-card-head">
      <h3>{{ $t('Now playing') }}</h3>
    </div>
    <div class="ui-switch-row">
      <div class="ui-switch-copy">
        <strong>{{ $t('Show the city of remote viewers') }}</strong>
        <span>{{ $t('Sends their IP address to ipwho.is.') }}</span>
      </div>
      <button
        type="button"
        class="ui-switch"
        role="switch"
        :aria-label="$t('Show the city of remote viewers')"
        :aria-checked="snapshot.viewer_location_lookup ? 'true' : 'false'"
        :disabled="saving"
        @click="patchSettings({ viewer_location_lookup: !snapshot.viewer_location_lookup })"
      >
        <span class="ui-switch-thumb"></span>
      </button>
    </div>
  </div>
  <div class="glass-card settings-card">
    <div class="settings-card-head">
      <h3>{{ $t('File permissions') }}</h3>
      <p>{{ $t('Saving PUID/PGID restarts running apps so new files stay owned correctly.') }}</p>
    </div>
    <form
      class="form-stack"
      @submit.prevent="patchSettings({ puid: Number(form.puid), pgid: Number(form.pgid) })"
    >
      <label class="ui-field"
        >PUID
        <input v-model.number="form.puid" type="number" min="1" class="ui-input font-mono" required />
      </label>
      <label class="ui-field"
        >PGID
        <input v-model.number="form.pgid" type="number" min="1" class="ui-input font-mono" required />
      </label>
      <button type="submit" class="ui-btn ui-btn-primary" :disabled="saving">
        {{ $t('Save and restart apps') }}
      </button>
    </form>
  </div>
  <div class="glass-card settings-card">
    <div class="settings-card-head">
      <span class="accent-badge">{{ $t('HOST') }}</span>
      <h3>{{ $t('System info') }}</h3>
      <p>
        {{ $t('Read-only. Changing bind mounts is a host/compose job; this UI does not remount disks.') }}
      </p>
    </div>
    <dl class="info-grid">
      <div>
        <dt>{{ $t('Version') }}</dt>
        <dd class="font-mono" :title="buildSha ? $t('Build {sha}', { sha: buildSha }) : undefined">
          {{ versionText || '—' }}
        </dd>
      </div>
      <div>
        <dt>{{ $t('Architecture') }}</dt>
        <dd class="font-mono">{{ archName(hostArch) }}</dd>
      </div>
      <div>
        <dt>{{ $t('CPU') }}</dt>
        <dd class="font-mono">
          {{ metrics.cpu_count || '—' }} {{ $t('cores ·') }}
          {{ metrics.cpu_percent != null ? Math.round(metrics.cpu_percent) + '%' : '—' }}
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
        <dt
          :title="
            $t(
              'The disk holding the manager itself. Your config, downloads and media are listed under Storage paths.',
            )
          "
        >
          {{ $t('System disk') }}
        </dt>
        <dd class="font-mono">
          <template v-if="metrics.disk?.total">
            {{ formatBytes(metrics.disk.used) }} {{ $t('used ·') }} {{ formatBytes(diskRemaining) }}
            {{ $t('free /') }} {{ formatBytes(metrics.disk.total) }}
            <span v-if="metrics.disk.percent != null">
              ({{ metrics.disk.percent < 1 ? '<1' : Math.round(metrics.disk.percent) }}%)</span
            >
          </template>
          <template v-else>—</template>
        </dd>
      </div>
      <div>
        <dt>{{ $t('Hardlinks') }}</dt>
        <dd>
          {{
            hardlinks == null
              ? '—'
              : hardlinks
                ? $t('Supported between downloads and media')
                : $t('Not available — *Arr will copy')
          }}
        </dd>
      </div>
      <div>
        <dt>{{ $t('Transcoding') }}</dt>
        <dd>
          {{ transcoding.available ? $t('Hardware GPU available') : $t('Software only') }}
          <small v-if="!transcoding.available" class="transcoding-hint">{{
            $t(
              'No GPU found. Pass /dev/dri into the container: on Unraid use the Intel/AMD GPU field, on Synology uncomment /dev/dri in docker-compose.yml, with Compose add compose.gpu.yml (compose.nvidia.yml for NVIDIA). Docker Desktop on macOS and Windows has no GPU passthrough.',
            )
          }}</small>
        </dd>
      </div>
    </dl>
  </div>
  <div class="glass-card settings-card">
    <div class="settings-card-head">
      <h3>{{ $t('Storage paths') }}</h3>
      <p>
        {{
          $t(
            'Filesystem format and capacity for config, downloads, and media. Edit mounts in docker-compose, not here.',
          )
        }}
      </p>
    </div>
    <div class="storage-table-wrap">
      <table class="storage-table">
        <thead>
          <tr>
            <th>{{ $t('Path') }}</th>
            <th>{{ $t('Format') }}</th>
            <th>{{ $t('Capacity') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in storageRows" :key="row.label">
            <td>
              <strong>{{ prettyLabel(row.label) }}</strong>
              <span class="path-line font-mono">{{ row.path }}</span>
            </td>
            <td class="font-mono">{{ row.fs_type || '—' }}</td>
            <td class="font-mono">{{ formatBytes(row.disk_used) }} / {{ formatBytes(row.disk_total) }}</td>
          </tr>
          <tr v-if="!storageRows.length">
            <td colspan="3" class="share-idle">
              {{
                $t(
                  'Storage details unavailable. Check that config, downloads, and media mounts are readable, then reload Settings.',
                )
              }}
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>

<style scoped src="../settingsPanel.css"></style>
<style scoped src="./settingsForms.css"></style>
