<script setup>
import { inject } from 'vue'

const { saving, usenet: usenetSettings } = inject('settings')
const { usenet, usenetForm, usenetClientNames, saveUsenet } = usenetSettings
</script>

<template>
  <div class="glass-card settings-card">
    <div class="settings-card-head">
      <h3>{{ $t('Usenet provider') }}</h3>
      <p>
        {{
          $t(
            'The news server from your Usenet provider. Saving sends it to SABnzbd and NZBGet. Usenet downloads never use the VPN.',
          )
        }}
      </p>
    </div>
    <div class="setting-status">
      <span class="setting-chip" :class="usenet.server ? 'is-on' : 'is-off'">{{
        usenet.server ? $t('Server saved') : $t('No server yet')
      }}</span>
      <span v-for="name in usenetClientNames" :key="name" class="setting-chip is-on"
        >{{ $t('Sends to') }} {{ name }}</span
      >
      <span v-if="!usenetClientNames.length" class="setting-chip is-warn">{{
        $t('No SABnzbd or NZBGet installed')
      }}</span>
    </div>
    <form class="form-stack" @submit.prevent="saveUsenet">
      <label class="ui-field"
        >{{ $t('Server') }}
        <input
          v-model.trim="usenetForm.host"
          class="ui-input font-mono"
          placeholder="news.example.com"
          autocomplete="off"
          required
        />
      </label>
      <div class="usenet-pair">
        <label class="ui-field"
          >{{ $t('Port') }}
          <input
            v-model.number="usenetForm.port"
            class="ui-input font-mono"
            type="number"
            min="1"
            max="65535"
          />
        </label>
        <label class="ui-field"
          >{{ $t('Connections') }}
          <input
            v-model.number="usenetForm.connections"
            class="ui-input font-mono"
            type="number"
            min="1"
            max="100"
          />
        </label>
      </div>
      <div class="usenet-pair">
        <label class="ui-field"
          >{{ $t('Username') }}
          <input v-model.trim="usenetForm.username" class="ui-input font-mono" autocomplete="off" />
        </label>
        <label class="ui-field"
          >{{ $t('Password') }}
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
          <span>{{
            $t('Encrypt the connection to the news server. Most providers use port 563 with SSL.')
          }}</span>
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
        {{
          $t(
            "NZB indexers such as NZBgeek or Usenet Crawler are added in Prowlarr → Indexers, as Generic Newznab with the site's API key. Prowlarr shares them with Sonarr and Radarr.",
          )
        }}
      </p>
    </form>
  </div>
</template>

<style scoped src="../settingsPanel.css"></style>
<style scoped src="./settingsForms.css"></style>
