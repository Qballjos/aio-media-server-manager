<script setup>
import { computed, inject, onBeforeUnmount, onMounted, ref } from 'vue'
import { apiRequest, readJson } from '../api.js'
import { t } from '../i18n/index.js'

const IDLE_MINUTES = 10
const DAYS = [
  { value: 0, label: 'Monday' },
  { value: 1, label: 'Tuesday' },
  { value: 2, label: 'Wednesday' },
  { value: 3, label: 'Thursday' },
  { value: 4, label: 'Friday' },
  { value: 5, label: 'Saturday' },
  { value: 6, label: 'Sunday' },
]

const { form, saving, patchSettings } = inject('settings')

const status = ref(null)
const statusLoading = ref(true)
const statusError = ref(false)
let timer = null

const selectedDays = computed(
  () =>
    new Set(
      String(form.value.power_save_days || '')
        .split(',')
        .filter(Boolean)
        .map(Number),
    ),
)
const timesDiffer = computed(() => form.value.power_save_start !== form.value.power_save_end)
const canSave = computed(() => !saving.value && selectedDays.value.size > 0 && timesDiffer.value)

const statusLine = computed(() => {
  const s = status.value
  if (!s) return ''
  if (!s.enabled) return t('Off. Apps keep running as usual.')
  if (s.quiet) return t('Quiet hours are active. Background tasks are on hold.')
  if (!s.in_window) return t('Outside the quiet hours.')
  if (s.blocked_reason === 'download') return t('Not quiet yet: a download is running.')
  if (s.blocked_reason === 'playback') return t('Not quiet yet: something is playing.')
  if (s.blocked_reason === 'maintenance') return t('Not quiet yet: a backup, restore or update is running.')
  return t('Waiting for {minutes} of {total} idle minutes.', { minutes: s.idle_minutes, total: IDLE_MINUTES })
})

const heldRows = computed(() =>
  Object.entries(status.value?.held || {}).map(([name, state]) => ({ name, state })),
)

function stateText(state) {
  if (state === 'held') return t('Held')
  if (state === 'unsupported') return t('Not supported')
  return t('Failed')
}
function stateClass(state) {
  if (state === 'held') return 'is-on'
  if (state === 'unsupported') return 'is-off'
  return 'is-bad'
}

async function loadStatus() {
  try {
    const res = await apiRequest('/api/power-save/status')
    const data = await readJson(res)
    if (!res.ok) throw new Error('status')
    status.value = data
    statusError.value = false
  } catch (_) {
    statusError.value = true
  } finally {
    statusLoading.value = false
  }
}

function toggleDay(day) {
  const next = new Set(selectedDays.value)
  if (next.has(day)) next.delete(day)
  else next.add(day)
  form.value.power_save_days = [...next].sort((a, b) => a - b).join(',')
}

async function save() {
  if (!canSave.value) return
  const ok = await patchSettings({
    power_save_enabled: !!form.value.power_save_enabled,
    power_save_start: form.value.power_save_start,
    power_save_end: form.value.power_save_end,
    power_save_days: form.value.power_save_days,
  })
  if (ok !== false) loadStatus()
}

onMounted(() => {
  loadStatus()
  timer = setInterval(loadStatus, 30000)
})
onBeforeUnmount(() => {
  clearInterval(timer)
})
</script>

<template>
  <div class="glass-card settings-card">
    <div class="settings-card-head">
      <h3>{{ $t('Schedule') }}</h3>
      <p>
        {{
          $t(
            'During quiet hours, the manager holds scheduled background tasks in some apps to save power. Apps keep running. The tasks resume when the window ends or when activity starts.',
          )
        }}
      </p>
    </div>

    <p v-if="statusLoading" class="share-meta" role="status">{{ $t('Checking the current state…') }}</p>
    <p v-else-if="statusError" class="share-meta" role="status">
      {{ $t('Could not load the power save status.') }}
    </p>
    <div v-else class="power-save-status" role="status" aria-live="polite">
      <strong>{{ statusLine }}</strong>
      <ul v-if="heldRows.length" class="power-save-held" :aria-label="$t('Apps')">
        <li v-for="row in heldRows" :key="row.name">
          <span class="font-mono">{{ row.name === 'state_file' ? $t('Saved state file') : row.name }}</span>
          <span class="setting-chip" :class="stateClass(row.state)">{{ stateText(row.state) }}</span>
        </li>
      </ul>
    </div>

    <form class="form-stack" @submit.prevent="save">
      <div class="ui-switch-row">
        <div class="ui-switch-copy">
          <strong id="power-save-enabled-label">{{ $t('Quiet hours') }}</strong>
          <span>{{
            $t('Off by default. Starts only when no download, playback or maintenance is running.')
          }}</span>
        </div>
        <button
          type="button"
          class="ui-switch"
          role="switch"
          aria-labelledby="power-save-enabled-label"
          :aria-checked="form.power_save_enabled ? 'true' : 'false'"
          @click="form.power_save_enabled = !form.power_save_enabled"
        >
          <span class="ui-switch-thumb"></span>
        </button>
      </div>

      <div class="power-save-times">
        <label class="ui-field"
          >{{ $t('Start') }}
          <input v-model="form.power_save_start" type="time" class="ui-input font-mono" />
        </label>
        <label class="ui-field"
          >{{ $t('End') }}
          <input v-model="form.power_save_end" type="time" class="ui-input font-mono" />
        </label>
      </div>
      <p v-if="!timesDiffer" class="ui-field-hint" role="alert">
        {{ $t('Start and end time must be different.') }}
      </p>

      <div class="ui-field">
        <span id="power-save-days-label">{{ $t('Days') }}</span>
        <div class="power-save-days" role="group" aria-labelledby="power-save-days-label">
          <button
            v-for="day in DAYS"
            :key="day.value"
            type="button"
            class="ui-btn ui-btn-ghost power-save-day"
            :class="{ 'is-active': selectedDays.has(day.value) }"
            :aria-pressed="selectedDays.has(day.value) ? 'true' : 'false'"
            :disabled="selectedDays.has(day.value) && selectedDays.size === 1"
            @click="toggleDay(day.value)"
          >
            <span class="power-save-check" aria-hidden="true">✓</span>{{ $t(day.label) }}
          </button>
        </div>
        <span class="ui-field-hint">{{ $t('At least one day stays selected.') }}</span>
      </div>

      <button type="submit" class="ui-btn ui-btn-primary" :disabled="!canSave">{{ $t('Save') }}</button>
    </form>
  </div>
</template>

<style scoped src="../settingsPanel.css"></style>
<style scoped src="./settingsForms.css"></style>
<style scoped>
.power-save-status {
  display: grid;
  gap: 0.6rem;
  margin: 0 0 1rem;
}
.power-save-held {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 0.4rem;
}
.power-save-held li {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  flex-wrap: wrap;
}
.power-save-times {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(10rem, 1fr));
  gap: 0.9rem;
}
.power-save-days {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
}
.power-save-day {
  min-height: 44px;
  gap: 0.35rem;
}
.power-save-day:not(.is-active) {
  color: var(--text-muted);
  background: transparent;
}
.power-save-day:not(.is-active) .power-save-check {
  visibility: hidden;
}
/* The last selected day is disabled so it cannot be cleared; it must still read as selected. */
.power-save-day.is-active:disabled {
  opacity: 1;
}
</style>
