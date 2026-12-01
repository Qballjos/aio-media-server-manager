<script setup>
import { inject } from 'vue'
import UiSelect from '../UiSelect.vue'

const { form, snapshot, saving, patchSettings, formatWhen, githubConfigured, updates } = inject('settings')
const { updatingApp, updateAllProgress, updateStep, updateElapsed, catalogUpdates, runUpdateCheck, updateOneApp, updateAllApps } = updates
</script>

<template>
  <div class="glass-card settings-card">
    <div class="settings-card-head">
      <h3>{{ $t('Updates') }}</h3>
      <p>{{ $t('Check GitHub in the host timezone (System). Apply can stay off (header notice only) or match the check schedule. Catalog apps can be applied in-place. A newer appliance image is notified only — pull and recreate on the host.') }}</p>
    </div>
    <p class="share-meta">{{ $t('Update alerts by push, Discord or e-mail are set in Settings → Notifications.') }}</p>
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

<style scoped src="../settingsPanel.css"></style>
<style scoped src="./settingsForms.css"></style>
