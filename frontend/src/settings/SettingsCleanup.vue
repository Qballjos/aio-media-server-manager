<script setup>
import { computed, inject, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { apiError, apiRequest, readJson } from '../api.js'
import { t } from '../i18n/index.js'

const { snapshot, saving, patchSettings, formatBytes } = inject('settings')

const scan = ref(null)
const loading = ref(true)
const error = ref('')
const job = ref({ state: 'idle', steps: [], results: [] })
const leftovers = reactive({ old_versions: true, old_logs: true, update_backups: false })
const shrink = reactive({})
const includePlex = ref(false)
const showLog = ref(false)
let timer = null

const KINDS = {
  old_versions: {
    title: 'Old program versions',
    hint: 'Copies of an app kept after an update, only needed to roll back.',
  },
  old_logs: { title: 'Old logs', hint: 'App logs older than 14 days.' },
  update_backups: {
    title: 'Settings backups from updates',
    hint: 'The restore point from your last update of each app. Keep it until you know the new version works.',
  },
}
const running = computed(() => job.value.state === 'running')
const leftoverRows = computed(() => (scan.value?.leftovers || []).filter((row) => KINDS[row.kind]))
const chosenLeftovers = computed(() =>
  leftoverRows.value.filter((row) => leftovers[row.kind] && row.count).map((row) => row.kind),
)
const databases = computed(() => scan.value?.databases || [])
const chosenShrink = computed(() =>
  databases.value
    .filter((db) => shrink[db.name] && (!db.needs_opt_in || includePlex.value))
    .map((db) => db.name),
)
const totalLeftover = computed(() =>
  leftoverRows.value.filter((row) => leftovers[row.kind]).reduce((sum, row) => sum + row.bytes, 0),
)
const freed = computed(
  () =>
    job.value.results.filter((r) => r.file === 'leftovers').reduce((s, r) => s + r.before, 0) +
    job.value.results
      .filter((r) => r.file && r.file !== 'leftovers' && r.ok)
      .reduce((s, r) => s + (r.before - r.after), 0),
)
const failures = computed(() => job.value.results.filter((r) => !r.ok))

async function load() {
  try {
    const res = await apiRequest('/api/cleanup')
    const data = await readJson(res)
    if (!res.ok) throw new Error(apiError(data, t('Could not scan for leftovers.')))
    scan.value = data
    job.value = data.job || job.value
    for (const db of data.databases) if (!(db.name in shrink)) shrink[db.name] = !db.needs_opt_in
    if (job.value.state === 'running') poll()
  } catch (err) {
    error.value = err.message
  } finally {
    loading.value = false
  }
}

function poll() {
  clearInterval(timer)
  timer = setInterval(async () => {
    try {
      const res = await apiRequest('/api/cleanup/status')
      job.value = await readJson(res)
      if (job.value.state !== 'running') {
        clearInterval(timer)
        await load()
      }
    } catch (_) {
      /* try again on the next tick */
    }
  }, 1000)
}

async function run(body, confirmText) {
  if (confirmText && !window.confirm(confirmText)) return
  error.value = ''
  try {
    const res = await apiRequest('/api/cleanup/run', { method: 'POST', body: JSON.stringify(body) })
    const data = await readJson(res)
    if (!res.ok) throw new Error(apiError(data, t('Cleanup could not start.')))
    job.value = { state: 'running', steps: [], results: [] }
    poll()
  } catch (err) {
    error.value = err.message
  }
}

const cleanLeftovers = () =>
  run(
    { leftovers: chosenLeftovers.value },
    leftovers.update_backups && chosenLeftovers.value.includes('update_backups')
      ? t('This removes the restore point from your last update of each app. Continue?')
      : '',
  )
const shrinkSelected = () =>
  run(
    { shrink: chosenShrink.value, include_plex: includePlex.value },
    t(
      'Each selected app is stopped for a moment, its settings are backed up, and it starts again afterwards. Continue?',
    ),
  )

function stepText(entry) {
  return `${new Date(entry.at * 1000).toLocaleTimeString()}  ${entry.message}`
}

onMounted(load)
onBeforeUnmount(() => clearInterval(timer))
</script>

<template>
  <div class="glass-card settings-card">
    <div class="settings-card-head">
      <h3>{{ $t('Clean up leftovers') }}</h3>
      <p>{{ $t('Remove files the manager keeps after updates. Your media libraries are never touched.') }}</p>
    </div>
    <p v-if="error" class="settings-error" role="alert">{{ error }}</p>
    <p v-if="loading" class="share-meta">{{ $t('Scanning…') }}</p>
    <ul v-else class="cleanup-list">
      <li v-for="row in leftoverRows" :key="row.kind">
        <label class="cleanup-row" :class="{ 'is-empty': !row.count }">
          <input v-model="leftovers[row.kind]" type="checkbox" :disabled="!row.count || running" />
          <span class="cleanup-text">
            <strong>{{ $t(KINDS[row.kind].title) }}</strong>
            <span>{{ $t(KINDS[row.kind].hint) }}</span>
          </span>
          <span class="cleanup-size font-mono">{{ row.count ? formatBytes(row.bytes) : $t('None') }}</span>
        </label>
      </li>
    </ul>
    <div class="share-row">
      <button
        type="button"
        class="ui-btn ui-btn-primary"
        :disabled="loading || running || !chosenLeftovers.length"
        @click="cleanLeftovers"
      >
        {{
          chosenLeftovers.length
            ? $t('Free {size}', { size: formatBytes(totalLeftover) })
            : $t('Nothing to clean up')
        }}
      </button>
    </div>
  </div>

  <div class="glass-card settings-card">
    <div class="settings-card-head">
      <h3>{{ $t('Shrink databases') }}</h3>
      <p>
        {{
          $t(
            'Repack each app’s database to reclaim space and speed it up. Each app stops briefly, its settings are backed up first, and it starts again afterwards.',
          )
        }}
      </p>
    </div>
    <p v-if="!loading && !databases.length" class="share-meta">
      {{ $t('No installed app has a database to shrink yet.') }}
    </p>
    <ul v-else class="cleanup-list">
      <li v-for="db in databases" :key="db.name">
        <label class="cleanup-row">
          <input v-model="shrink[db.name]" type="checkbox" :disabled="running" />
          <span class="cleanup-text">
            <strong>{{ db.display_name }}</strong>
            <span
              >{{ db.files.map((f) => f.name).join(', ')
              }}<template v-if="db.running"> · {{ $t('running, will restart') }}</template></span
            >
          </span>
          <span class="cleanup-size font-mono">{{ formatBytes(db.bytes) }}</span>
        </label>
        <label v-if="db.needs_opt_in" class="cleanup-optin">
          <input v-model="includePlex" type="checkbox" :disabled="running" />
          <span>{{
            $t(
              'Include Plex. Its database is large and a failed shrink can damage your library, so only do this with a recent backup.',
            )
          }}</span>
        </label>
      </li>
    </ul>
    <div v-if="databases.length" class="share-row">
      <button
        type="button"
        class="ui-btn ui-btn-primary"
        :disabled="running || !chosenShrink.length"
        @click="shrinkSelected"
      >
        {{ $t('Shrink selected') }}
      </button>
    </div>
  </div>

  <div v-if="job.state !== 'idle'" class="glass-card settings-card" role="status">
    <div class="settings-card-head">
      <h3>
        <template v-if="running">{{ $t('Cleaning up…') }}</template>
        <template v-else-if="job.state === 'failed'">{{ $t('Cleanup stopped') }}</template>
        <template v-else>{{ $t('Cleanup finished') }}</template>
      </h3>
      <p v-if="!running && job.state === 'done'">{{ $t('Freed {size}.', { size: formatBytes(freed) }) }}</p>
      <p v-else-if="running">{{ job.steps[job.steps.length - 1]?.message || $t('Starting…') }}</p>
    </div>
    <ul v-if="job.results.some((r) => r.file && r.file !== 'leftovers')" class="cleanup-results">
      <li
        v-for="(r, i) in job.results.filter((x) => x.file && x.file !== 'leftovers')"
        :key="i"
        :class="r.ok ? 'is-ok' : 'is-bad'"
      >
        <strong>{{ r.app }}</strong> {{ r.file }}
        <span class="font-mono">{{
          r.ok ? `${formatBytes(r.before)} → ${formatBytes(r.after)}` : r.reason
        }}</span>
      </li>
    </ul>
    <p v-if="failures.length && !running" class="share-meta">
      {{ $t('Anything that failed was left as it was.') }}
    </p>
    <button type="button" class="cleanup-toggle" :aria-expanded="showLog" @click="showLog = !showLog">
      {{ showLog ? $t('Hide details') : $t('Show details') }}
    </button>
    <pre v-show="showLog" class="cleanup-log font-mono" tabindex="0" :aria-label="$t('Cleanup log')">{{
      job.steps.map(stepText).join('\n')
    }}</pre>
  </div>

  <div class="glass-card settings-card">
    <div class="settings-card-head">
      <h3>{{ $t('After each update') }}</h3>
      <p>
        {{
          $t(
            'Delete the settings backup an update made as soon as the update succeeds. Leave this off to keep a restore point until the next update.',
          )
        }}
      </p>
    </div>
    <div class="ui-switch-row">
      <div class="ui-switch-copy">
        <strong>{{ $t('Remove the update backup after success') }}</strong>
      </div>
      <button
        type="button"
        class="ui-switch"
        role="switch"
        :aria-label="$t('Remove the update backup after success')"
        :aria-checked="snapshot.cleanup_after_update ? 'true' : 'false'"
        :disabled="saving"
        @click="patchSettings({ cleanup_after_update: !snapshot.cleanup_after_update })"
      >
        <span class="ui-switch-thumb"></span>
      </button>
    </div>
  </div>
</template>

<style scoped src="../settingsPanel.css"></style>
<style scoped src="./settingsForms.css"></style>
<style scoped>
.cleanup-list,
.cleanup-results {
  list-style: none;
  margin: 1rem 0;
  padding: 0;
  display: grid;
  gap: 0.5rem;
}
.cleanup-row {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  gap: 0.8rem;
  align-items: center;
  padding: 0.7rem 0.85rem;
  border-radius: var(--radius-tile);
  background: color-mix(in srgb, var(--text-main) 5%, transparent);
  cursor: pointer;
}
.cleanup-row.is-empty {
  opacity: 0.6;
  cursor: default;
}
.cleanup-row input,
.cleanup-optin input {
  width: 1.1rem;
  height: 1.1rem;
  accent-color: var(--color-primary);
}
.cleanup-text {
  display: grid;
  gap: 0.15rem;
  min-width: 0;
  overflow-wrap: anywhere;
}
.cleanup-text span {
  font-size: 0.85rem;
  color: var(--text-muted);
}
.cleanup-size {
  color: var(--text-dim);
  font-size: 0.85rem;
}
.cleanup-optin {
  display: flex;
  gap: 0.6rem;
  align-items: flex-start;
  margin: 0.4rem 0.85rem 0;
  font-size: 0.85rem;
  color: var(--color-warning-fg);
}
.cleanup-results li {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 0.4rem;
  font-size: 0.9rem;
}
.cleanup-results .is-bad span {
  color: var(--color-danger-fg);
}
.cleanup-results .is-ok span {
  color: var(--color-success-fg);
}
.cleanup-toggle {
  background: none;
  border: 0;
  padding: 0.3rem 0;
  color: var(--text-muted);
  font: inherit;
  font-size: 0.85rem;
  cursor: pointer;
}
.cleanup-toggle:focus-visible {
  outline: 2px solid var(--color-primary);
  outline-offset: 2px;
}
.cleanup-log {
  margin: 0.5rem 0 0;
  padding: 0.75rem 0.9rem;
  max-height: 12rem;
  overflow: auto;
  border-radius: 0.7rem;
  background: rgba(8, 12, 24, 0.82);
  color: #cfe3ff;
  font-size: 0.8rem;
  line-height: 1.55;
  white-space: pre-wrap;
}
@media (max-width: 640px) {
  .cleanup-row {
    grid-template-columns: auto minmax(0, 1fr);
  }
  .cleanup-size {
    grid-column: 2;
  }
}
</style>
