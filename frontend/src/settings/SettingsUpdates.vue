<script setup>
import { computed, inject } from 'vue'
import UiSelect from '../UiSelect.vue'
import { t } from '../i18n/index.js'
import { appIconSrc } from '../appIcons.js'
import UpdateProgress from '../UpdateProgress.vue'

const { form, snapshot, saving, patchSettings, formatWhen, githubConfigured, updates } = inject('settings')
const {
  updatingApp,
  updateAllProgress,
  updateStep,
  updateElapsed,
  updateProgress,
  updateLog,
  updateResults,
  catalogUpdates,
  runUpdateCheck,
  updateOneApp,
  updateAllApps,
} = updates

const status = computed(() => snapshot.value.updates || {})
const available = computed(() => status.value.available || [])
const busy = computed(() => !!updatingApp.value || !!updateAllProgress.value)

// Rows: apps still waiting for an update, then the apps finished in this visit (their log stays readable).
const rows = computed(() => {
  const finished = new Map(updateResults.value.map((row) => [row.name, row]))
  const pending = available.value
    .filter((item) => !finished.has(item.name))
    .map((item) => ({
      ...item,
      state:
        updatingApp.value === item.name
          ? 'running'
          : updateAllProgress.value && item.kind !== 'appliance'
            ? 'queued'
            : 'idle',
    }))
  const done = updateResults.value.map((row) => ({
    ...row,
    state: row.ok ? (row.stopped ? 'stopped' : 'done') : 'failed',
  }))
  return [...pending, ...done]
})
function percent(row) {
  if (row.state === 'running') return updateProgress.value
  return row.state === 'idle' || row.state === 'queued' ? 0 : 100
}
function resultText(row) {
  if (row.state === 'done') return t('Updated to {version}', { version: row.latest_version })
  if (row.state === 'stopped') return t('Updated, but stopped: {reason}', { reason: row.stopped })
  if (row.state === 'failed') return t('Not updated: {reason}', { reason: row.reason })
  return ''
}
</script>

<template>
  <div class="glass-card settings-card updates-card">
    <div class="updates-summary">
      <span class="updates-badge" :class="available.length ? 'is-waiting' : 'is-current'" aria-hidden="true">
        <svg
          v-if="available.length"
          viewBox="0 0 24 24"
          width="22"
          height="22"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          stroke-linejoin="round"
        >
          <path d="M12 4v11" />
          <path d="m7 10 5 5 5-5" />
          <path d="M5 20h14" />
        </svg>
        <svg
          v-else
          viewBox="0 0 24 24"
          width="22"
          height="22"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          stroke-linejoin="round"
        >
          <path d="m5 12.5 4.5 4.5L19 7.5" />
        </svg>
      </span>
      <div class="updates-summary-text">
        <h3>
          <template v-if="!available.length">{{ $t('Everything is up to date') }}</template>
          <template v-else-if="available.length === 1">{{ $t('1 update available') }}</template>
          <template v-else>{{ $t('{count} updates available', { count: available.length }) }}</template>
        </h3>
        <p>
          <template v-if="status.last_check_at">{{
            $t('Last checked {when}', { when: formatWhen(status.last_check_at) })
          }}</template>
          <template v-else>{{ $t('Not checked yet') }}</template>
          <template v-if="status.last_apply_at">
            · {{ $t('Last update {when}', { when: formatWhen(status.last_apply_at) }) }}</template
          >
        </p>
      </div>
      <div class="updates-summary-actions">
        <button type="button" class="ui-btn ui-btn-ghost" :disabled="saving || busy" @click="runUpdateCheck">
          {{ $t('Check now') }}
        </button>
        <button
          v-if="catalogUpdates.length > 1"
          type="button"
          class="ui-btn ui-btn-primary"
          :disabled="busy || saving"
          @click="updateAllApps"
        >
          {{ $t('Update all {count}', { count: catalogUpdates.length }) }}
        </button>
      </div>
    </div>

    <p v-if="status.paused" class="updates-note is-warning" role="status">
      {{ $t('Automatic updates are paused: {reason}', { reason: status.paused_reason }) }}
    </p>
    <p v-if="updateAllProgress" class="updates-note" role="status">{{ updateAllProgress }}</p>

    <ul v-if="rows.length" class="updates-list">
      <li v-for="row in rows" :key="row.name" class="updates-row" :class="`is-${row.state}`">
        <span class="updates-icon" aria-hidden="true">
          <img v-if="appIconSrc(row.name)" :src="appIconSrc(row.name)" alt="" width="40" height="40" />
          <svg
            v-else
            viewBox="0 0 24 24"
            width="22"
            height="22"
            fill="none"
            stroke="currentColor"
            stroke-width="1.8"
            stroke-linecap="round"
            stroke-linejoin="round"
          >
            <rect x="4" y="5" width="16" height="11" rx="2" />
            <path d="M9 20h6M12 16v4" />
          </svg>
        </span>
        <div class="updates-main">
          <strong class="updates-name">{{ row.display_name || row.name }}</strong>
          <span class="updates-versions font-mono">
            <span class="updates-ver">{{ row.installed_version || '—' }}</span>
            <svg
              viewBox="0 0 24 24"
              width="14"
              height="14"
              fill="none"
              stroke="currentColor"
              stroke-width="2"
              stroke-linecap="round"
              stroke-linejoin="round"
              aria-label="to"
              role="img"
            >
              <path d="M5 12h14M13 6l6 6-6 6" />
            </svg>
            <span class="updates-ver is-new">{{ row.latest_version }}</span>
          </span>
          <span v-if="row.kind === 'appliance'" class="updates-hint">{{ row.apply_hint }}</span>
        </div>
        <div v-if="row.state === 'idle' && row.kind !== 'appliance'" class="updates-actions">
          <a class="ui-btn ui-btn-ghost" :href="`#/catalog?q=${encodeURIComponent(row.name)}`">{{
            $t('Open in Catalog')
          }}</a>
          <button type="button" class="ui-btn ui-btn-primary" :disabled="busy" @click="updateOneApp(row)">
            {{ $t('Update') }}
          </button>
        </div>

        <UpdateProgress
          v-if="row.state !== 'idle'"
          class="updates-progress"
          :id="row.name"
          :label="row.display_name || row.name"
          :state="row.state"
          :percent="percent(row)"
          :step="updateStep"
          :elapsed="updateElapsed"
          :detail="resultText(row)"
          :log="row.state === 'running' ? updateLog : row.history || []"
        />
      </li>
    </ul>
    <p v-else class="updates-empty">{{ $t('Catalog apps are on their latest versions.') }}</p>

    <p v-if="status.appliance" class="updates-footnote">
      {{ $t('Appliance {version}', { version: status.appliance.installed_version }) }}
      <template v-if="!status.appliance.running_sha"> · {{ $t('local build (no image SHA)') }}</template>
      · {{ $t('A newer appliance image is only announced here. Pull and recreate it on the host.') }}
    </p>
  </div>

  <div class="glass-card settings-card">
    <div class="settings-card-head">
      <h3>{{ $t('Schedule') }}</h3>
      <p>
        {{
          $t(
            'Times use the host timezone set under System. Alerts by push, Discord or e-mail are set in Settings → Notifications.',
          )
        }}
      </p>
    </div>
    <form
      class="form-stack"
      @submit.prevent="
        patchSettings({
          update_check_schedule: form.update_check_schedule,
          update_apply_schedule: form.update_apply_schedule,
          update_time: form.update_time,
          update_weekday: Number(form.update_weekday),
          update_day_of_month: Number(form.update_day_of_month),
        })
      "
    >
      <label class="ui-field"
        >{{ $t('Check for updates') }}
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
      <label class="ui-field"
        >{{ $t('Install updates') }}
        <UiSelect
          v-model="form.update_apply_schedule"
          :options="[
            { value: 'off', label: $t('Never (notify only)') },
            { value: 'same', label: $t('Right after each check') },
            { value: 'daily', label: $t('Daily') },
            { value: 'weekly', label: $t('Weekly') },
            { value: 'monthly', label: $t('Monthly') },
          ]"
        />
      </label>
      <label class="ui-field"
        >{{ $t('Time of day') }}
        <input v-model="form.update_time" type="time" class="ui-input font-mono" />
      </label>
      <label
        v-if="form.update_check_schedule === 'weekly' || form.update_apply_schedule === 'weekly'"
        class="ui-field"
        >{{ $t('Weekday') }}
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
      <label
        v-if="form.update_check_schedule === 'monthly' || form.update_apply_schedule === 'monthly'"
        class="ui-field"
        >{{ $t('Day of month') }}
        <input
          v-model.number="form.update_day_of_month"
          type="number"
          min="1"
          max="28"
          class="ui-input font-mono"
        />
      </label>
      <button type="submit" class="ui-btn ui-btn-primary" :disabled="saving">
        {{ $t('Save schedule') }}
      </button>
    </form>
  </div>

  <div class="glass-card settings-card">
    <div class="settings-card-head">
      <h3>{{ $t('GitHub token') }}</h3>
      <p>
        {{
          $t(
            'Optional. Catalog installs and scheduled update checks stay under the authenticated rate limit.',
          )
        }}
      </p>
    </div>
    <p class="share-meta">{{ githubConfigured ? $t('A token is saved.') : $t('No token configured.') }}</p>
    <form class="form-stack" @submit.prevent="patchSettings({ github_token: form.github_token })">
      <label class="ui-field"
        >{{ $t('Personal access token (blank clears it)') }}
        <input v-model="form.github_token" type="password" class="ui-input font-mono" autocomplete="off" />
      </label>
      <button type="submit" class="ui-btn ui-btn-primary" :disabled="saving">{{ $t('Save token') }}</button>
    </form>
  </div>
</template>

<style scoped src="../settingsPanel.css"></style>
<style scoped src="./settingsForms.css"></style>
<style scoped>
.updates-summary {
  display: flex;
  align-items: center;
  gap: 1rem;
  flex-wrap: wrap;
}
.updates-summary-text {
  flex: 1 1 14rem;
  min-width: 0;
}
.updates-summary-text h3 {
  margin: 0;
  font-size: var(--text-title, 1.15rem);
  color: var(--text-heading);
}
.updates-summary-text p {
  margin: 0.2rem 0 0;
  color: var(--text-muted);
  font-size: var(--text-body);
}
.updates-summary-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.6rem;
}
.updates-badge {
  flex: none;
  display: grid;
  place-items: center;
  width: 2.75rem;
  height: 2.75rem;
  border-radius: 50%;
}
.updates-badge.is-current {
  background: var(--color-success-bg);
  color: var(--color-success-fg);
}
.updates-badge.is-waiting {
  background: var(--color-warning-bg);
  color: var(--color-warning-fg);
}

.updates-note {
  margin: 1rem 0 0;
  padding: 0.6rem 0.85rem;
  border-radius: var(--radius-tile);
  background: color-mix(in srgb, var(--text-main) 7%, transparent);
  font-size: var(--text-body);
}
.updates-note.is-warning {
  background: var(--color-warning-bg);
  color: var(--color-warning-fg);
}

.updates-list {
  list-style: none;
  margin: 1.1rem 0 0;
  padding: 0;
  display: grid;
  gap: 0.6rem;
}
.updates-row {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: 0.6rem 0.9rem;
  padding: 0.8rem 0.9rem;
  border-radius: var(--radius-tile);
  background: color-mix(in srgb, var(--text-main) 5%, transparent);
  border: 1px solid color-mix(in srgb, var(--text-main) 10%, transparent);
}
.updates-row.is-running {
  border-color: var(--color-primary);
}
.updates-row.is-failed {
  border-color: var(--color-danger-fg);
}
.updates-row.is-queued {
  opacity: 0.7;
}
.updates-icon {
  display: grid;
  place-items: center;
  width: 2.5rem;
  height: 2.5rem;
  border-radius: 0.7rem;
  overflow: hidden;
  color: var(--text-muted);
}
.updates-icon img {
  width: 100%;
  height: 100%;
  object-fit: contain;
}
.updates-main {
  display: grid;
  gap: 0.25rem;
  min-width: 0;
}
.updates-name {
  color: var(--text-heading);
  overflow-wrap: anywhere;
}
.updates-versions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.4rem;
  font-size: 0.85rem;
  color: var(--text-dim);
}
.updates-ver {
  overflow-wrap: anywhere;
}
.updates-ver.is-new {
  color: var(--color-success-fg);
  font-weight: 600;
}
.updates-hint {
  font-size: var(--text-body);
  color: var(--text-muted);
}
.updates-actions {
  display: flex;
  gap: 0.5rem;
  flex-wrap: wrap;
  justify-content: flex-end;
}

.updates-progress {
  grid-column: 1 / -1;
}

.updates-empty {
  margin: 1.1rem 0 0;
  color: var(--text-muted);
}
.updates-footnote {
  margin: 1.1rem 0 0;
  font-size: 0.85rem;
  color: var(--text-dim);
}

@media (max-width: 640px) {
  .updates-row {
    grid-template-columns: auto minmax(0, 1fr);
  }
  .updates-actions {
    grid-column: 1 / -1;
    justify-content: stretch;
  }
  .updates-actions .ui-btn {
    flex: 1 1 0;
    min-height: 44px;
  }
  .updates-summary-actions {
    width: 100%;
  }
  .updates-summary-actions .ui-btn {
    flex: 1 1 0;
  }
}
</style>
